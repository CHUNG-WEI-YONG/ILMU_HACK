"""Kawan local companion. Start with python app.py."""
import argparse
import errno
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import hmac
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import socket
import sys
from http.cookies import SimpleCookie
import threading
import urllib.error
from urllib.parse import urlsplit, parse_qs
import time
import uuid
from datetime import datetime
import database
from database import transaction, init, visitor
from assistant_plan import respond, flight_rows
from config import configure
import providers as p
import alarms
import insights
import workflows

ROOT = Path(__file__).resolve().parent
APP = ""
DEMO = ""
DEMO_KEY = secrets.token_urlsafe(24)
RATE_WINDOW, RATE_LIMIT = 600, int(os.getenv("KAWAN_RATE_LIMIT", "30"))
_recent, _recent_lock = {}, threading.Lock()

def allow_request(who):
    """Per-visitor sliding window so one tab or script cannot drain the shared ILMU quota."""
    now = time.monotonic()
    with _recent_lock:
        stamps = [t for t in _recent.get(who, []) if now - t < RATE_WINDOW]
        if len(stamps) >= RATE_LIMIT:
            _recent[who] = stamps
            return False
        stamps.append(now)
        _recent[who] = stamps
        if len(_recent) > 5000:
            for key in [k for k, v in _recent.items() if not v or now - v[-1] > RATE_WINDOW]:
                _recent.pop(key, None)
        return True

def keep_awake(stop, url, every):
    """Free hosts sleep after idle time; a light /health ping keeps first visits instant."""
    import urllib.request
    while not stop.wait(every):
        try:
            urllib.request.urlopen(url, timeout=20).close()
        except OSError:
            pass

def encoded(obj):
    return json.dumps(obj, sort_keys=True, separators=(",",":"), ensure_ascii=False)

class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status

def require(ok, msg, status=400):
    if not ok:
        raise Problem(msg,status)

def memory():
    with transaction() as db:
        return dict(db.execute("SELECT name,mild,budget FROM memory").fetchone())

def draft(data):
    key, prompt = data.get("key",""), data.get("prompt","").strip()
    area=data.get("area","")
    require(isinstance(area,str) and len(area)<=100,"Invalid area.")
    trip=data.get("trip")
    require(trip is None or isinstance(trip,dict),"Invalid trip settings")
    request_text=encoded([prompt,area,trip]) if trip else encoded([prompt,area]) if area else prompt
    require(re.fullmatch("[a-zA-Z0-9-]{12,80}",key) and 1 <= len(prompt) <= 800,"Invalid request or request key")
    require(allow_request(visitor.get() or "local"),"You're sending requests very quickly. Please wait a few minutes and try again.",429)
    # Record the claim before planning, including before any remote model call.
    with transaction() as db:
        old = db.execute("SELECT * FROM intents WHERE id=?", (key,)).fetchone()
        if old:
            require(old["prompt"] == request_text,"Request key already belongs to a different request",409)
            failed=db.execute("SELECT message FROM planning_errors WHERE id=?",(key,)).fetchone()
            if failed:
                raise Problem(failed[0])
            require(old["plan_id"],"Planning is in progress or was interrupted. Check Activity.",409)
            return {"id":old["plan_id"]}
        db.execute("INSERT INTO intents VALUES(?,?,NULL)",(key,request_text))
    prefs = memory()
    if area:
        prefs["user_selected_area"]=area
    try:
        alarm=alarms.proposal(prompt)
        if alarm:
            answer=alarm.get("message") or ("Reminder saved." if alarm["status"]=="saved" else "What time should I remind you?")
            items=[]
        else:
            prepared=workflows.prepare(prompt,prefs,data.get("trip"))
            answer,items=prepared if prepared is not None else respond(prompt,prefs)
    except (ValueError,KeyError,OSError) as err:
        message=str(err) if isinstance(err,ValueError) else "This service is temporarily unavailable. Please try again later."
        with transaction() as db:
            db.execute("INSERT INTO planning_errors VALUES(?,?)",(key,message))
        raise Problem(message) from err
    saved=save_plan(prompt,answer,items,key,reminder=alarm if alarm and alarm["status"]!="info" else None)
    insights.log("plan","+".join(sorted({i["provider"] for i in items})) or ("reminder" if alarm else "chat"))
    if alarm and alarm["status"]=="saved":insights.log("reminder")
    return saved

def store_reminder(db,pid,reminder):
    if reminder["status"]=="saved":
        db.execute("ATTACH DATABASE ? AS reminder_store",(str(database.DATA/"reminders.sqlite3"),))
        due=datetime.fromtimestamp(reminder["due"],alarms.MYT)
        reminder["id"]=alarms.add(due.isoformat(),reminder["title"],db)
    db.execute("INSERT OR REPLACE INTO reminder_plans VALUES(?,?)",(pid,encoded(reminder)))

def finish_reminder(pid,data):
    with transaction() as db:
        row=db.execute("SELECT details FROM reminder_plans WHERE id=?",(pid,)).fetchone()
        require(row,"Reminder request not found",404)
        spec=json.loads(row[0])
        if spec["status"]!="saved":
            date=datetime.fromisoformat(data["due"])
            if date.tzinfo is None:date=date.replace(tzinfo=alarms.MYT)
            spec.update(status="saved",due=int(date.timestamp()))
            store_reminder(db,pid,spec)
            db.execute("UPDATE responses SET answer='Reminder saved.' WHERE id=?",(pid,))
            insights.log("reminder")
    return {"id":pid}

def save_plan(prompt,answer,items,key=None,reminder=None):
    signature = [(i["provider"],i["id"],i["amount"]) for i in items]
    pid = hashlib.sha256(encoded(sorted(signature)).encode()).hexdigest()[:24]
    if any("details" in item for item in items):
        pid=hashlib.sha256(encoded([signature,[r.get("details") for r in items]]).encode()).hexdigest()[:24]
    if not items:
        pid = hashlib.sha256(("answer/"+key).encode()).hexdigest()[:24]
    if visitor.get():
        pid = hashlib.sha256((visitor.get()+pid).encode()).hexdigest()[:24]
    with transaction() as db:
        if reminder:store_reminder(db,pid,reminder)
        db.execute("INSERT OR REPLACE INTO responses VALUES(?,?)",(pid,answer))
        db.execute("INSERT OR IGNORE INTO plans VALUES(?,?,?,?,?)",(pid,prompt,encoded(items),sum(i["amount"] for i in items),"draft" if items else "advice"))
        db.execute("UPDATE plans SET prompt=? WHERE id=? AND status='draft'",(prompt,pid))
        if key:
            db.execute("UPDATE intents SET plan_id=? WHERE id=?",(pid,key))
    return {"id":pid}

def demo_draft(data):
    service=data.get("service")
    require(service in ("grab","airasia","ride","shopee"),"Choose a demo service.")
    require(all(p.base(k)==DEMO+"/"+k for k in (service,"payment")),"This workspace has a custom connection. The demo requires simulated checkout.",409)
    item=next((r for r in p.offers(service) if r["id"]==data.get("offer")),None)
    require(item,"That offer is unavailable.",404)
    fields={"grab":["delivery"],"shopee":["delivery"],"ride":["pickup","destination"],"airasia":[]}[service]
    details={}
    for field in fields:
        value=data.get(field)
        require(isinstance(value,str) and 1<=len(value.strip())<=120,"Enter a valid "+field+" location.")
        details[field]=" ".join(value.split())
    if service=="ride":
        require(details["pickup"].casefold()!=details["destination"].casefold(),"Choose a different destination.")
    item["details"]=details
    if service=="airasia":
        start,end=item["title"].split(" → ")
        prompt=f"Flight from {start} to {end}"
        answer="Sample route only. Once paid, manage the booking in Flights."
    elif service=="ride":
        prompt=f'{item["title"]}: {details["pickup"]} → {details["destination"]}'
        answer="Fixed demo fare. Review your pickup and destination before payment."
    else:
        prompt=f'{item["title"]} · Deliver to {details["delivery"]}'
        answer="Review your item and delivery point before payment."
    return save_plan(prompt,answer,[item])

def demo_identity(provider):
    return "kawan-sandbox/" + provider

def legacy_demo_operation(op):
    """A v5 loopback URL alone cannot identify which adapter handled the order."""
    if not re.fullmatch(r"http://127\.0\.0\.1:\d+/" + re.escape(op["provider"]), op["base"]):
        return False
    with transaction("sandbox") as db:
        return db.execute("SELECT 1 FROM events WHERE id=? AND provider=? AND payload=?",
                          (op["id"], op["provider"], op["payload"])).fetchone() is not None

def read_plan(pid):
    with transaction() as db:
        row = db.execute("SELECT * FROM plans WHERE id=?",(pid,)).fetchone()
        require(row,"Plan not found",404)
        obj = dict(row)
        obj["items"] = json.loads(obj["items"])
        reply=db.execute("SELECT answer FROM responses WHERE id=?",(pid,)).fetchone()
        obj["answer"]=reply[0] if reply else ""
        alarm=db.execute("SELECT details FROM reminder_plans WHERE id=?",(pid,)).fetchone()
        if alarm:obj["reminder"]=json.loads(alarm[0])
        flights=[r for r in obj["items"] if r["provider"]=="airasia"]
        if flights and obj["status"]=="draft" and not flight_rows(obj["prompt"],flights):
            obj.update(status="unavailable",answer="This older draft does not match the requested flight. Submit your request again.")
        obj["operations"] = []
        obj["checked_in"]=bool(db.execute("SELECT 1 FROM checkins WHERE id=?",(pid,)).fetchone())
        for op in db.execute("SELECT * FROM operations WHERE id LIKE ? ORDER BY rowid",(pid+".%",)):
            receipt=json.loads(op["result"]) if op["result"] else {"status":"checking"}
            url=receipt.get("checkout_url","")
            if op["provider"]=="payment" and re.match(r"^http://127\.0\.0\.1:\d+/checkout#",url):
                if op["base"]==demo_identity("payment") or legacy_demo_operation(op):
                    receipt["checkout_url"]="/checkout#"+url.split("#",1)[1]
            obj["operations"].append({"provider":op["provider"], **receipt})
        return obj

def operate(pid, provider, payload, slot=""):
    oid = pid+"."+provider
    if slot:
        oid+="."+slot.lower()
    endpoint = p.base(provider)
    embedded = endpoint == DEMO + "/" + provider
    identity = demo_identity(provider) if embedded else endpoint
    with transaction() as db:
        old = db.execute("SELECT * FROM operations WHERE id=?",(oid,)).fetchone()
        if old:
            require(old["payload"]==encoded(payload),"Order changed. Reconcile the original operation.",409)
            if old["base"] != identity:
                require(embedded and legacy_demo_operation(old),"Adapter changed. Reconcile the original operation.",409)
                db.execute("UPDATE operations SET base=? WHERE id=?",(identity,oid))
            result = json.loads(old["result"]) if old["result"] else {}
            if result.get("status") in ("paid","declined","confirmed"):
                return result
        else:
            db.execute("INSERT INTO operations VALUES(?,?,?,?,NULL)",(oid,provider,identity,encoded(payload)))
    try:
        if old:
            result = p.remote(provider,"/operations/"+oid)
        else:
            result = p.remote(provider,"/operations",payload,oid)
        require(result.get("id")==oid and result.get("amount")==payload["amount"] and result.get("currency")=="MYR","Receipt does not match this operation",502)
        require(result.get("status") in (("paid","pending","declined") if provider=="payment" else ("confirmed","pending")), "Invalid provider status",502)
        require(isinstance(result.get("reference"),str),"Missing provider reference",502)
        if provider=="payment" and result["status"]=="pending":
            u=urlsplit(result.get("checkout_url",""))
            require(u.scheme=="https" and u.hostname or (u.scheme=="http" and u.hostname in ("127.0.0.1","localhost")),"Invalid checkout URL",502)
        with transaction() as db:
            # Never overwrite terminal evidence with an earlier concurrent response.
            current = db.execute("SELECT result FROM operations WHERE id=?",(oid,)).fetchone()[0]
            if current and json.loads(current)["status"] in ("paid","declined","confirmed"):
                return json.loads(current)
            db.execute("UPDATE operations SET result=? WHERE id=?",(encoded(result),oid))
        return result
    except (OSError,ValueError,KeyError) as err:
        raise Problem("Provider result is uncertain. Check status again. No purchase request will be resent.",409) from err

def checkout(pid, start):
    order = read_plan(pid)
    require(order["status"] not in ("advice","unavailable"),"This response contains no verified payable plan.",409)
    if order["status"] in ("completed","declined"):
        return order
    for item in order["items"]:
        if "details" in item:
            require(all(p.base(k)==DEMO+"/"+k for k in (item["provider"],"payment")),"The demo service configuration has changed.",409)
    with transaction() as db:
        if start:
            db.execute("UPDATE plans SET status='checkout' WHERE id=? AND status='draft'",(pid,))
        else:
            require(order["status"]!="draft","Review this plan and start checkout first.")
    payment = operate(pid,"payment",dict(plan_id=pid,amount=order["total"],currency="MYR"))
    if payment["status"]=="pending":
        return read_plan(pid)
    status = "declined"
    if payment["status"]=="paid":
        for item in order["items"]:
            payload=dict(plan_id=pid,item_id=item["id"],amount=item["amount"],currency="MYR",payment_reference=payment["reference"])
            if "details" in item:
                payload["details"]=item["details"]
            result=operate(pid,item["provider"],payload,item.get("details",{}).get("slot",""))
            if result["status"]!="confirmed":
                return read_plan(pid)
        status="completed"
    with transaction() as db:
        changed=db.execute("UPDATE plans SET status=? WHERE id=? AND status<>?",(status,pid,status)).rowcount
    if changed and status=="completed":
        insights.log("order","+".join(sorted({i["provider"] for i in order["items"]})))
    return read_plan(pid)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def output(self, data, status=200, mime="application/json"):
        if mime=="application/json":
            data=encoded(data).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        if getattr(self,"new_cookie",None):
            self.send_header("Set-Cookie",self.new_cookie)
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(data)
    def handle_api(self,post):
        sandbox=self.server.is_sandbox
        origin=DEMO if sandbox else APP
        hosted = not sandbox and getattr(self.server,"hosted",False)
        host=self.headers.get("Host","")
        if not hosted:
            require(host == urlsplit(origin).netloc,"Use the printed localhost address",403)
        path=urlsplit(self.path).path
        data={}
        if post:
            source=self.headers.get("Origin")
            valid_hosts={host, *self.server.public_hosts} if hosted else set()
            require(not source or (hosted and urlsplit(source).scheme in ("http","https") and urlsplit(source).netloc in valid_hosts) or source==origin,"Invalid origin",403)
            require(self.headers.get_content_type()=="application/json","Expected JSON",415)
            length=int(self.headers.get("Content-Length","0"))
            require(0<length<=12000,"Invalid body size")
            data=json.loads(self.rfile.read(length))
            require(isinstance(data,dict),"Expected JSON object")
        if sandbox:
            return self.sandbox(path,post,data)
        if path=="/health" and not post:
            return self.output({"status":"ok"})
        if path in ("/checkout","/checkout/details","/checkout/decision","/pay.js"):
            return self.sandbox(path,post,data)
        if hosted and (path in ("/","/index.html") or path.startswith("/api/")):
            cookies=SimpleCookie()
            cookies.load(self.headers.get("Cookie",""))
            entry=cookies.get("kawan_session")
            sid=entry.value if entry else ""
            if not re.fullmatch("[0-9a-f]{64}",sid):
                require(path in ("/","/index.html"),"Open the desk in a new tab and allow cookies.",401)
                sid=secrets.token_hex(32)
                self.new_cookie="kawan_session="+sid+"; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"
                if host.split(":")[0] not in ("127.0.0.1","localhost"):
                    self.new_cookie+="; Secure"
            visitor.set(hashlib.sha256(sid.encode()).hexdigest())
            if path.startswith("/api/"):
                init()
        if not post and path=="/api/state":
            with transaction() as db:
                ids=[r[0] for r in db.execute("SELECT id FROM plans ORDER BY rowid DESC LIMIT 50")]
            return self.output(dict(memory=memory(),plans=[read_plan(i) for i in ids],feedback=insights.ratings(),providers={k:("Demo" if p.base(k).startswith(DEMO+"/") else "Configured") for k in p.NAMES},model="ILMU companion" if p.base("model") else "Demo companion"))
        if post and path=="/api/preferences":
            name=data.get("name","").strip()
            budget=data.get("budget")
            require(1<=len(name)<=32 and type(budget) is int and 0<=budget<=10000000 and type(data.get("mild")) is bool,"Invalid preferences")
            with transaction() as db:
                db.execute("UPDATE memory SET name=?,mild=?,budget=? WHERE id=1",(name,data["mild"],budget))
            return self.output(memory())
        if post and path=="/api/plans":
            return self.output(draft(data))
        reminder=re.fullmatch(r"/api/plans/([a-f0-9]{24})/reminder",path)
        if post and reminder:
            return self.output(finish_reminder(reminder[1],data))
        if path=="/api/reminders" and not post:
            return self.output({"alarms":alarms.listing(),"push_key":self.server.push_key if hasattr(self.server,"push_key") else ""})
        if post and path=="/api/reminders":
            ident=alarms.add(data["due"],data["title"])
            insights.log("reminder")
            return self.output({"id":ident})
        if post and path=="/api/feedback":
            pid=data.get("id","")
            require(re.fullmatch("[a-f0-9]{24}",pid) and read_plan(pid),"Plan not found",404)
            return self.output(insights.rate(pid,data.get("rating"),data.get("comment","")))
        if not post and path=="/api/insights":
            return self.output(insights.summary())
        if post and path=="/api/reminders/due":
            return self.output({"alerts":alarms.claim_due()})
        if post and path=="/api/reminders/subscribe":
            alarms.subscribe(data)
            return self.output({"subscribed":True})
        if not post and path.startswith("/api/demo/services/"):
            key=path.split("/")[-1]
            require(key in p.NAMES,"Unknown service",404)
            with transaction() as db:
                ops=[dict(r) for r in db.execute("SELECT id,result FROM operations WHERE provider=? ORDER BY rowid DESC LIMIT 8",(key,))]
            return self.output({"service":p.NAMES[key],"mode":"Demo" if p.base(key).startswith(DEMO+"/") else "Configured","catalog":[{"id":i,"title":t,"amount_sen":a} for i,t,a,_ in p.CATALOG.get(key,[])],"demo_vouchers":workflows.VOUCHERS if key=="grab" else [],"operations":[{"id":r["id"],"status":(json.loads(r["result"]) if r["result"] else {}).get("status","checking")} for r in ops],"adapter_routes":([] if key=="payment" else ["GET /catalog"])+["POST /operations","GET /operations/{id}"]})
        if not post and path=="/api/demo/catalog":
            return self.output({key:[dict(id=i,title=t,amount=a) for i,t,a,_ in p.CATALOG[key]] for key in p.CATALOG})
        if post and path=="/api/demo/draft":
            return self.output(demo_draft(data))
        if post and path=="/api/demo/check-in":
            order=read_plan(data.get("id",""))
            require(order["status"]=="completed" and any(i["provider"]=="airasia" for i in order["items"]),"A confirmed flight booking is required.",409)
            with transaction() as db:
                db.execute("INSERT OR IGNORE INTO checkins VALUES(?)",(order["id"],))
            return self.output({"checked_in":True})
        m=re.fullmatch(r"/api/plans/([a-f0-9]{24})/(checkout|sync)",path)
        if post and m:
            return self.output(checkout(m[1],m[2]=="checkout"))
        if not post and path in ("/","/index.html"):
            insights.log("visit")
        return self.asset(path,post,["index.html","style.css","ui.js","voice.js","services.js","extras.js","insights.js","sw.js","icon.svg","manifest.webmanifest"])
    def asset(self,path,post,allowed):
        name=path.lstrip("/") or "index.html"
        require(not post and name in allowed,"Not found",404)
        mime={"webmanifest":"application/manifest+json","svg":"image/svg+xml"}.get(name.rsplit(".",1)[-1]) or mimetypes.guess_type(name)[0] or "text/plain"
        self.output((ROOT/"static"/name).read_bytes(),mime=mime+"; charset=utf-8")
    def sandbox(self,path,post,data):
        if path in ("/checkout/decision","/checkout/details") and post:
            oid=data.get("id","")
            with transaction("sandbox") as db:
                row=db.execute("SELECT * FROM events WHERE id=? AND provider='payment'",(oid,)).fetchone()
                require(row and hmac.compare_digest(row["secret"],str(data.get("token",""))),"Invalid checkout",403)
                if path=="/checkout/details":
                    return self.output({"status":row["status"],"amount":json.loads(row["payload"])["amount"]})
                decision=data.get("decision")
                require(decision in ("paid","declined"),"Invalid choice")
                db.execute("UPDATE events SET status=? WHERE id=? AND status='pending'",(decision,oid))
                status=db.execute("SELECT status FROM events WHERE id=?",(oid,)).fetchone()[0]
            return self.output({"status":status})
        if path in ("/checkout","/pay.js","/style.css"):
            return self.asset("/pay.html" if path=="/checkout" else path,post,["pay.html","pay.js","style.css"])
        m=re.fullmatch(r"/(grab|ride|airasia|shopee|payment)/(catalog|operations)(?:/([a-zA-Z0-9.\-]{1,100}))?",path)
        require(m,"Not found",404)
        key,action,oid=m.groups()
        require(hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+DEMO_KEY),"Adapter authentication required",401)
        if action=="catalog":
            require(not post and key in p.CATALOG and not oid,"Invalid catalog")
            return self.output({"items":[dict(id=i,title=t,amount=a,tags=g) for i,t,a,g in p.CATALOG[key]]})
        with transaction("sandbox") as db:
            if post:
                require(not oid,"Invalid operation URL")
                oid=self.headers.get("Idempotency-Key","")
                require(re.fullmatch(r"[a-zA-Z0-9.\-]{1,100}",oid),"Idempotency-Key required")
                require(data.get("currency")=="MYR" and type(data.get("amount")) is int and data["amount"]>0,"Invalid amount")
                if key!="payment":
                    prices={i:a for i,t,a,g in p.CATALOG[key]}
                    expected=prices.get(data.get("item_id"))
                    require(expected is not None,"Offer unavailable")
                    details=data.get("details",{})
                    if details.get("voucher"):
                        deal=workflows.voucher({"amount":expected},details.get("slot")) if key=="grab" else None
                        require(deal and details["voucher"]==deal["code"],"Voucher unavailable")
                        expected-=deal["discount"]
                    require(expected==data["amount"],"Offer price changed")
                db.execute("INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?)",(oid,key,encoded(data),"pending" if key=="payment" else "confirmed",uuid.uuid4().hex[:12],secrets.token_urlsafe(24)))
            row=db.execute("SELECT * FROM events WHERE id=? AND provider=?",(oid,key)).fetchone()
            require(row,"Operation has no receipt. Do not retry automatically.",404)
            require(not post or row["payload"]==encoded(data),"Key conflict",409)
            result=dict(id=oid,reference=row["reference"],status=row["status"],currency="MYR",amount=json.loads(row["payload"])["amount"])
            if key=="payment":
                result["checkout_url"]=DEMO+"/checkout#"+oid+"/"+row["secret"]+"/"+str(result["amount"])
        return self.output(result)
    def dispatch(self,post):
        scope=visitor.set("")
        try:
            self.handle_api(post)
        except Problem as err:
            self.output({"error":str(err)},err.status)
        except (KeyError,ValueError,TypeError,AttributeError) as err:
            self.output({"error":str(err)},400)
        except Exception as err:
            print("Request failed:",type(err).__name__,flush=True)
            self.output({"error":"Service unavailable. Check Activity for existing operations."},503)
        finally:
            visitor.reset(scope)
    def do_GET(self):
        self.dispatch(False)
    def do_POST(self):
        self.dispatch(True)

class KawanHTTPServer(ThreadingHTTPServer):
    if os.name == "nt":
        allow_reuse_address = False
        def server_bind(self):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

class ListenerError(Exception):
    pass

def bind_listener(name, host, port, automatic):
    try:
        return KawanHTTPServer((host, port), Handler)
    except OSError as exc:
        blocked = (exc.errno in (errno.EACCES, errno.EADDRINUSE)
                   or getattr(exc, "winerror", None) in (10013, 10048))
        if not (automatic and port and blocked):
            raise ListenerError(f"{name} could not listen on {host}:{port}. {exc}") from exc
    try:
        server = KawanHTTPServer((host, 0), Handler)
    except OSError as exc:
        raise ListenerError(f"{name} could not open an automatically assigned port on {host}. {exc}") from exc
    print(f"{name} port {port} is unavailable. Using port {server.server_port}.", flush=True)
    return server

@contextmanager
def servers(port=None, sandbox_port=None, hosted=False):
    global APP,DEMO
    init()
    alarms.init()
    insights.init()
    with bind_listener("Website", "0.0.0.0" if hosted else "127.0.0.1",
                       8765 if port is None else port, port is None and not hosted) as main, \
         bind_listener("Demo API", "127.0.0.1", 8766 if sandbox_port is None else sandbox_port,
                       sandbox_port is None) as demo:
        APP="http://127.0.0.1:"+str(main.server_port)
        DEMO="http://127.0.0.1:"+str(demo.server_port)
        main.is_sandbox=False
        main.push_key=alarms.push_key()
        stop=threading.Event()
        if main.push_key:threading.Thread(target=alarms.worker,args=(stop,),daemon=True).start()
        public=os.getenv("KAWAN_KEEPALIVE_URL") or os.getenv("RENDER_EXTERNAL_URL","")
        if hosted and public.startswith("https://") and os.getenv("KAWAN_KEEPALIVE","1")!="0":
            threading.Thread(target=keep_awake,args=(stop,public.rstrip("/")+"/health",int(os.getenv("KAWAN_KEEPALIVE_SECONDS","600"))),daemon=True).start()
        main.hosted=hosted
        main.public_hosts={v.strip() for key in ("REPLIT_DEV_DOMAIN","REPLIT_DOMAINS","KAWAN_PUBLIC_HOST") for v in os.getenv(key,"").split(",") if v.strip()}
        demo.is_sandbox=True
        for key in p.NAMES:
            if not p.base(key):
                os.environ["KAWAN_"+key.upper()+"_URL"]=DEMO+"/"+key
                os.environ["KAWAN_"+key.upper()+"_TOKEN"]=DEMO_KEY
        threading.Thread(target=demo.serve_forever,daemon=True).start()
        try:
            yield main
        finally:
            stop.set()
            demo.shutdown()

if __name__=="__main__":
    configure(ROOT / ".env")
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=os.getenv("PORT") or None)
    parser.add_argument("--hosted",action="store_true")
    parser.add_argument("--sandbox-port",type=int)
    parser.add_argument("--open",action="store_true")
    args=parser.parse_args()
    try:
        with servers(args.port,args.sandbox_port,args.hosted) as server:
            print("Kawan is ready at "+APP,flush=True)
            if args.open:
                import webbrowser
                webbrowser.open(APP)
            server.serve_forever()
    except ListenerError as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        pass

