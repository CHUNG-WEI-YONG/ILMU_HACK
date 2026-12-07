"""HTTP integration tests using isolated storage and ephemeral ports."""
import concurrent.futures
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app
import database

def request(url,data=None):
    headers={"Content-Type":"application/json"}
    req=urllib.request.Request(url,data=None if data is None else json.dumps(data).encode(),headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=20) as response:
            return response.status,json.load(response)
    except urllib.error.HTTPError as e:
        return e.code,json.load(e)

class Workflow(unittest.TestCase):
    def test_resume_v5_checkout_after_sandbox_port_change(self):
        code, draft = self.post("/api/demo/draft", dict(service="shopee",offer="s1",delivery="Port migration test"))
        self.assertEqual(code,200,draft)
        pid = draft["id"]
        oid, token = self.checkout(pid)
        with database.transaction() as db:
            receipt = json.loads(db.execute("SELECT result FROM operations WHERE id=?", (oid,)).fetchone()[0])
            legacy = "http://127.0.0.1:1"
            receipt["checkout_url"] = receipt["checkout_url"].replace(app.DEMO, legacy)
            db.execute("UPDATE operations SET base=?, result=? WHERE id=?",
                       (legacy+"/payment",app.encoded(receipt),oid))
        order=app.read_plan(pid)
        self.assertEqual(order["operations"][0]["checkout_url"], f"/checkout#{oid}/{token}/1890")
        self.assertEqual(self.post("/checkout/decision",dict(id=oid,token=token,decision="paid"))[0],200)
        for _ in range(2):
            code,order=self.post("/api/plans/"+pid+"/sync",{})
            self.assertEqual((code,order["status"]),(200,"completed"))
        with database.transaction("sandbox") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE id LIKE ?",(pid+".%",)).fetchone()[0],2)

    def test_listener_fallback_only_for_default_conflicts(self):
        import errno
        from unittest.mock import Mock
        listener=Mock(server_port=49321)
        for reason in (errno.EACCES,errno.EADDRINUSE):
            with patch.object(app,"KawanHTTPServer",side_effect=[OSError(reason,"unavailable"),listener]) as bind:
                self.assertIs(app.bind_listener("Website","127.0.0.1",8765,True),listener)
                self.assertEqual([c.args[0] for c in bind.call_args_list],[("127.0.0.1",8765),("127.0.0.1",0)])
        with patch.object(app,"KawanHTTPServer",side_effect=PermissionError(errno.EACCES,"blocked")) as bind:
            with self.assertRaises(app.ListenerError):
                app.bind_listener("Website","0.0.0.0",8080,False)
            bind.assert_called_once()
        with patch.object(app,"KawanHTTPServer",side_effect=OSError(errno.EINVAL,"invalid")) as bind:
            with self.assertRaises(app.ListenerError):
                app.bind_listener("Website","127.0.0.1",8765,True)
            bind.assert_called_once()

    def test_airport_bundle_weather_and_three_distinct_reservations(self):
        entry=dict(key=uuid.uuid4().hex,prompt="Tomorrow I go to airport",area="UTM",trip=dict(pickup="UTM",airport="Senai Airport",departure="14:00"))
        with patch("workflows.forecast",return_value="Weather test: rain possible"):
            code,result=self.post("/api/plans",entry)
        self.assertEqual(code,200,result)
        pid=result["id"]
        order=app.read_plan(pid)
        self.assertIn("Weather test",order["answer"])
        self.assertEqual([i["details"]["slot"] for i in order["items"]],["Breakfast","Transfer","Lunch"])
        self.assertEqual(order["total"],4000)
        oid,token=self.checkout(pid)
        self.post("/checkout/decision",dict(id=oid,token=token,decision="paid"))
        for _ in range(2):
            code,order=self.post("/api/plans/"+pid+"/sync",{})
            self.assertEqual(code,200,order)
            self.assertEqual(order["status"],"completed")
            self.assertEqual(len({r["id"] for r in order["operations"]}),4)

    def test_dinner_wallet_and_api_directory(self):
        pid=self.draft("help me to order a grab food for tonight dinner , apply all the discount and voucher in my grab account")
        order=app.read_plan(pid)
        self.assertEqual(order["total"],950)
        self.assertEqual(order["items"][0]["details"]["voucher"],"DINNER3")
        oid,token=self.checkout(pid)
        self.post("/checkout/decision",dict(id=oid,token=token,decision="paid"))
        self.assertEqual(self.post("/api/plans/"+pid+"/sync",{})[1]["status"],"completed")
        for key in app.p.NAMES:
            code,info=request(app.APP+"/api/demo/services/"+key)
            self.assertEqual(code,200)
            self.assertEqual(info["mode"],"Demo")
            self.assertNotIn(token,json.dumps(info))
        code,shop=self.post("/api/demo/draft",dict(service="shopee",offer="s1",delivery="Campus"))
        self.assertEqual(code,200,shop)

    def test_chat_reminder_saved_once_and_delivered(self):
        req={"key":uuid.uuid4().hex,"prompt":"remind me tomorrow at 10 AM to pack my passport"}
        code,reply=self.post("/api/plans",req)
        self.assertEqual(code,200,reply)
        self.assertEqual(self.post("/api/plans",req)[1],reply)
        alarm=app.read_plan(reply["id"])["reminder"]
        self.assertEqual(alarm["title"],"Pack my passport")
        self.assertEqual(alarm["status"],"saved")
        self.assertEqual([r["id"] for r in app.alarms.listing() if r["title"]==alarm["title"]],[alarm["id"]])
        with database.transaction("reminders") as db:
            db.execute("UPDATE alarms SET due=0 WHERE id=?",(alarm["id"],))
        self.assertEqual(len(self.post("/api/reminders/due",{})[1]["alerts"]),1)
        self.assertFalse(self.post("/api/reminders/due",{})[1]["alerts"])

    def test_reminder_keeps_purpose_while_asking_for_missing_time(self):
        pid=self.draft("Remind me tomorrow to bring the lab notebook")
        pending=app.read_plan(pid)["reminder"]
        self.assertEqual((pending["status"],pending["title"]),("needs_time","Bring the lab notebook"))
        url="/api/plans/"+pid+"/reminder"
        for clock in ["08:20","09:30"]:
            self.assertEqual(self.post(url,{"due":pending["date"]+"T"+clock})[0],200)
        saved=app.read_plan(pid)["reminder"]
        self.assertEqual(app.datetime.fromtimestamp(saved["due"],app.alarms.MYT).strftime("%H:%M"),"08:20")
        self.assertEqual([r["id"] for r in app.alarms.listing() if r["title"]==pending["title"]],[saved["id"]])

    def test_reminder_local_clock_and_languages(self):
        now=app.datetime(2026,12,6,16,25,tzinfo=app.alarms.MYT)
        for prompt,expected,title in [
            ("set an alarm at ten o'clock to study","06 22:00","Study"),
            ("Remind me in five minutes to check my lunch","06 16:30","Check my lunch"),
            ("remind me tomorrow at 730pm to call Mum","07 19:30","Call Mum"),
            ("明天晚上八点半提醒我交作业","07 20:30","交作业"),
            ("ingatkan saya untuk pergi kelas esok pukul 8 pagi","07 08:00","Pergi kelas")]:
            with self.subTest(prompt=prompt):
                r=app.alarms.proposal(prompt,now)
                self.assertEqual(r["status"],"saved")
                self.assertEqual(r["title"],title)
                self.assertEqual(app.datetime.fromtimestamp(r["due"],app.alarms.MYT).strftime("%d %H:%M"),expected)

    def test_model_wrapped_json_and_invalid_id(self):
        import assistant_plan
        def result(content):
            return {"choices":[{"message":{"content":content}}]}
        prefs=app.memory()
        with patch.dict(os.environ,{"KAWAN_MODEL_URL":"https://example.com/v1","KAWAN_MODEL_NAME":"test"}):
            wrapped="```json\n"+json.dumps({"answer":"Meal","selections":[{"provider":"GrabFood","id":"g1"}]})+"\n```"
            with patch.object(assistant_plan,"remote",return_value=result(wrapped)):
                self.assertEqual(assistant_plan.respond("rice",prefs)[1][0]["id"],"g1")
            with patch.object(assistant_plan,"remote",return_value=result(wrapped.replace("g1","invented"))):
                self.assertEqual(assistant_plan.respond("rice",prefs)[1],[])
    def test_service_handoffs(self):
        catalog=request(app.APP+"/api/demo/catalog")[1]
        self.assertEqual(set(catalog),{"grab","airasia","ride","shopee"})
        for entry in [dict(service="ride",offer="r1",pickup="UTM",destination="Senai Airport"),
                      dict(service="grab",offer="g1",delivery="UTM main gate"),
                      dict(service="airasia",offer="a3")]:
            status,draft=self.post("/api/demo/draft",entry)
            self.assertEqual(status,200,draft)
            self.assertEqual(self.post("/api/demo/draft",entry)[1],draft)
            pid=draft["id"]
            self.assertEqual(self.post("/api/demo/check-in",{"id":pid})[0],409)
            oid,token=self.checkout(pid)
            self.post("/checkout/decision",{"id":oid,"token":token,"decision":"paid"})
            order=self.post("/api/plans/"+pid+"/sync",{})[1]
            self.assertEqual(order["status"],"completed")
            if entry["service"]=="airasia":
                self.assertIn("Sibu",order["prompt"])
                for _ in range(2):
                    self.assertTrue(self.post("/api/demo/check-in",{"id":pid})[1]["checked_in"])
                self.assertTrue(app.read_plan(pid)["checked_in"])
            else:
                self.assertEqual(self.post("/api/demo/check-in",{"id":pid})[0],409)
        self.assertEqual(self.post("/api/demo/draft",dict(service="ride",offer="r1",pickup="utm",destination="UTM"))[0],400)

    def test_location_context(self):
        args={"key":uuid.uuid4().hex,"prompt":"Get a Grab ride","area":"UTM main campus"}
        status,out=self.post("/api/plans",args)
        self.assertEqual(status,200,out)
        order=app.read_plan(out["id"])
        self.assertIn("UTM main campus",order["answer"])
        self.assertEqual(order["items"],[])
        self.assertEqual(self.post("/api/plans",{**args,"area":"Sibu"})[0],409)
    def test_hosted_visitors_and_same_origin_checkout(self):
        def call(path, cookie="", data=None):
            headers={"Cookie":cookie,"Content-Type":"application/json","Origin":"https://demo.example"}
            req=urllib.request.Request(app.APP+path,headers=headers,data=None if data is None else json.dumps(data).encode())
            with urllib.request.urlopen(req,timeout=10) as response:
                if path=="/":
                    return response.headers["Set-Cookie"].split(";")[0]
                return json.load(response)
        with patch.object(self.server,"hosted",True),patch.object(self.server,"public_hosts",{"demo.example"}):
            alice,bob=call("/"),call("/")
            self.assertNotEqual(alice,bob)
            args={"key":uuid.uuid4().hex,"prompt":"chicken rice"}
            pid=call("/api/plans",alice,args)["id"]
            self.assertEqual(call("/api/state",bob)["plans"],[])
            self.assertNotEqual(pid,call("/api/plans",bob,args)["id"])
            order=call("/api/plans/"+pid+"/checkout",alice,{})
            link=order["operations"][0]["checkout_url"]
            self.assertTrue(link.startswith("/checkout#"))
            oid,token,_=link.split("#")[1].split("/")
            decision={"id":oid,"token":token,"decision":"paid"}
            self.assertEqual(call("/checkout/decision",alice,decision)["status"],"paid")
            self.assertEqual(call("/api/plans/"+pid+"/sync",alice,{})["status"],"completed")

    def test_ilmu_answer_and_flight_guard(self):
        import assistant_plan
        prompt="i want to go to airport for a flight to senai from sibu at 1200pm tomorrow , help me"
        original=app.p.remote
        calls=[]
        def respond(key,path,payload=None,operation=None):
            if key!="model":
                return original(key,path,payload,operation)
            calls.append(payload)
            request=json.loads(payload["messages"][1]["content"])["request"]
            if request==prompt:
                reply={"answer":"For Sibu to Senai tomorrow at noon, where are you leaving from in Sibu?","selections":[{"provider":"airasia","id":"a1"}]}
            elif request=="Explain check-in":
                reply={"answer":"Check-in confirms you intend to travel.","selections":[]}
            else:
                reply={"answer":"I found a matching rice dish.","selections":[{"provider":"grab","id":"g1"}]}
            return {"choices":[{"message":{"content":json.dumps(reply)}}]}
        with patch.dict(os.environ,{"KAWAN_MODEL_URL":"https://example.com/v1","KAWAN_MODEL_NAME":"test-model"}),patch.object(assistant_plan,"remote",respond):
            pid=self.draft(prompt)
            order=app.read_plan(pid)
            self.assertIn("Sibu to Senai",order["answer"])
            self.assertEqual(order["items"],[])
            self.assertEqual(self.post("/api/plans/"+pid+"/checkout",{})[0],409)
            self.assertEqual(app.read_plan(self.draft("Explain check-in"))["status"],"advice")
            self.assertEqual(app.read_plan(self.draft("Find chicken rice"))["total"],1250)
            self.assertEqual(calls[0]["model"],"test-model")

    def test_chat_ride_booking_is_payable(self):
        order=app.read_plan(self.draft("Book a Grab from UTM to JB Sentral at 3pm"))
        self.assertEqual(order["status"],"draft")
        self.assertEqual(order["items"][0]["details"],{"pickup":"UTM","destination":"JB Sentral"})
        oid,token=self.checkout(order["id"])
        self.post("/checkout/decision",{"id":oid,"token":token,"decision":"paid"})
        self.assertEqual(self.post("/api/plans/"+order["id"]+"/sync",{})[1]["status"],"completed")
        self.assertEqual(app.read_plan(self.draft("从UTM打车到新山关卡"))["items"][0]["details"]["destination"],"新山关卡")
        self.assertEqual(app.read_plan(self.draft("Grab from UTM to JB Sentral under RM10"))["items"],[])
        self.assertEqual(app.read_plan(self.draft("I need a taxi to KL Sentral"))["items"],[])

    def test_feedback_and_insights(self):
        pid=self.draft("Find chicken rice")
        self.assertEqual(self.post("/api/feedback",{"id":pid,"rating":1,"comment":"Quick and easy"}),(200,{"saved":True}))
        self.assertEqual(self.post("/api/feedback",{"id":pid,"rating":5})[0],400)
        self.assertEqual(self.post("/api/feedback",{"id":"0"*24,"rating":1})[0],404)
        self.assertEqual(request(app.APP+"/api/state")[1]["feedback"][pid],1)
        stats=request(app.APP+"/api/insights")[1]
        self.assertGreaterEqual(stats["plans"],1)
        self.assertIn("Quick and easy",[c["comment"] for c in stats["comments"]])

    def test_ilmu_outage_falls_back_to_catalog(self):
        import assistant_plan
        def down(*args,**kwargs):
            raise TimeoutError("model timed out")
        with patch.dict(os.environ,{"KAWAN_MODEL_URL":"https://example.com/v1","KAWAN_MODEL_NAME":"m"}),patch.object(assistant_plan,"remote",down):
            answer,items=assistant_plan.respond("Find chicken rice",app.memory())
        self.assertEqual([i["id"] for i in items],["g1"])
        self.assertIn(assistant_plan.OFFLINE_NOTE,answer)
        bad={"choices":[{"message":{"content":"{not json"}}]}
        with patch.dict(os.environ,{"KAWAN_MODEL_URL":"https://example.com/v1","KAWAN_MODEL_NAME":"m"}),patch.object(assistant_plan,"remote",return_value=bad):
            self.assertEqual(assistant_plan.respond("{chicken rice",app.memory())[1][0]["id"],"g1")

    def test_rate_limit_and_pwa_assets(self):
        with patch.object(app,"RATE_LIMIT",2):
            self.assertEqual([app.allow_request("rate-test") for _ in range(3)],[True,True,False])
        self.assertTrue(app.allow_request("someone-else"))
        with urllib.request.urlopen(app.APP+"/manifest.webmanifest",timeout=10) as r:
            self.assertTrue(r.headers["Content-Type"].startswith("application/manifest+json"))
            self.assertEqual(json.load(r)["short_name"],"Kawan")

    def test_model_summary_is_one_sentence(self):
        import workflows
        self.assertEqual(workflows.reply_language("Tomorrow I go to the airport at 2pm"),"English")
        self.assertEqual(workflows.reply_language("明天我去机场"),"Simplified Chinese")
        self.assertEqual(workflows.reply_language("Esok saya pergi ke lapangan terbang"),"Bahasa Melayu")
        self.assertEqual(workflows.one_sentence("Two meals and a ride. Details:\n- 08:00 Breakfast"),"Two meals and a ride.")
        long="A"*50+". "+"B"*300
        self.assertEqual(workflows.one_sentence(long),"A"*50+".")

    def test_dotenv_server_settings(self):
        from config import configure
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{},clear=True):
            path=Path(tmp)/".env"
            path.write_text("ILMU_API_KEY='test-only'\nILMU_BASE_URL=https://example.com/v1/chat/completions\nILMU_MODEL=example\n",encoding="utf-8-sig")
            configure(path)
            self.assertEqual(app.p.base("model"),"https://example.com/v1")
            self.assertEqual(os.environ["KAWAN_MODEL_TOKEN"],"test-only")
            self.assertEqual(os.environ["KAWAN_MODEL_NAME"],"example")

    def test_offline_direction_and_legacy_draft(self):
        prompt="flight to senai from sibu at 1200pm tomorrow"
        order=app.read_plan(self.draft(prompt))
        self.assertEqual(order["status"],"advice")
        wrong=app.read_plan(self.draft("flight to KL"))
        with database.transaction() as db:
            db.execute("UPDATE plans SET prompt=? WHERE id=?",(prompt,wrong["id"]))
        self.assertEqual(self.post("/api/plans/"+wrong["id"]+"/checkout",{})[0],409)
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        database.DATA=Path(cls.tmp.name)
        cls.env=patch.dict(os.environ,{k:"" for k in os.environ if k.startswith("KAWAN_")})
        cls.env.start()
        cls.ctx=app.servers(0,0)
        cls.server=cls.ctx.__enter__()
        threading.Thread(target=cls.server.serve_forever,daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.ctx.__exit__(None,None,None)
        cls.env.stop()
        cls.tmp.cleanup()
    def post(self,path,data):
        return request(app.APP+path,data)
    def draft(self,prompt):
        status,value=self.post("/api/plans",{"key":uuid.uuid4().hex,"prompt":prompt})
        self.assertEqual(status,200,value)
        return value["id"]
    def checkout(self,pid):
        status,value=self.post("/api/plans/"+pid+"/checkout",{})
        self.assertEqual(status,200,value)
        return value["operations"][0]["checkout_url"].split("#")[1].split("/")[:2]
    def test_parallel_authorization_and_fulfillment(self):
        pid=self.draft("chicken rice and USB-C cable under RM30")
        self.assertEqual(pid,self.draft("USB-C cable and chicken rice under RM30"))
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            list(pool.map(lambda _:self.post("/api/plans/"+pid+"/checkout",{}),range(6)))
        oid,token=self.checkout(pid)
        args={"id":oid,"token":token,"decision":"paid"}
        self.assertEqual(request(app.DEMO+"/checkout/decision",{**args,"token":"bad"})[0],403)
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            list(pool.map(lambda _:request(app.DEMO+"/checkout/decision",args),range(6)))
            list(pool.map(lambda _:self.post("/api/plans/"+pid+"/sync",{}),range(8)))
        order=self.post("/api/plans/"+pid+"/sync",{})[1]
        self.assertEqual(order["status"],"completed")
        self.assertEqual(order["total"],2540)
        with database.transaction("sandbox") as db:
            count=db.execute("SELECT COUNT(*) FROM events WHERE id LIKE ?",(pid+".%",)).fetchone()[0]
        self.assertEqual(count,3)
    def test_uncertain_response_only_queries_receipt(self):
        pid=self.draft("flight to Penang")
        original=app.p.remote
        methods=[]
        def lost(key,path,payload=None,operation=None):
            if key=="payment":
                methods.append("GET" if payload is None else "POST")
            result=original(key,path,payload,operation)
            if key=="payment" and payload is not None:
                raise OSError("Response lost after committing")
            return result
        with patch.object(app.p,"remote",lost):
            self.assertEqual(self.post("/api/plans/"+pid+"/checkout",{})[0],409)
            self.checkout(pid)
        self.assertEqual(methods,["POST","GET"])
    def test_decline_and_replay(self):
        pid=self.draft("canvas tote bag")
        oid,token=self.checkout(pid)
        for choice in ("declined","paid"):
            _,out=request(app.DEMO+"/checkout/decision",dict(id=oid,token=token,decision=choice))
            self.assertEqual(out["status"],"declined")
        state=self.post("/api/plans/"+pid+"/sync",{})[1]
        self.assertEqual(state["status"],"declined")
        self.assertEqual(len(state["operations"]),1)
    def test_replayed_intent_and_budget(self):
        args=dict(key=uuid.uuid4().hex,prompt="chicken rice under RM1")
        r=self.post("/api/plans",args)
        self.assertEqual(r[0],400)
        self.assertEqual(r,self.post("/api/plans",args))
        self.assertEqual(self.post("/api/plans",{**args,"prompt":"flight to KL"})[0],409)
    def test_preferences(self):
        initial=app.memory()
        try:
            self.assertEqual(self.post("/api/preferences",dict(name="Milo",budget=1200,mild=True))[0],200)
            self.assertEqual(app.memory()["name"],"Milo")
            self.assertEqual(self.post("/api/plans",dict(key=uuid.uuid4().hex,prompt="chicken rice"))[0],400)
        finally:
            self.post("/api/preferences",{**initial,"mild":bool(initial["mild"])})
if __name__=="__main__":
    unittest.main()

