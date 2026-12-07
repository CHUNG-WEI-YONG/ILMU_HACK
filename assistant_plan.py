"""Produce answers with catalog-grounded, optionally payable plans."""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from decimal import Decimal
from providers import offers, remote
from planner import WORDS, terms

def flight_rows(prompt, rows):
    # The demo has no dated inventory. Accept only explicit, supported route-only lookups.
    airports = {"penang":"penang","pen":"penang","kl":"kuala lumpur","kul":"kuala lumpur","kuala lumpur":"kuala lumpur",
                "senai":"johor bahru","jhb":"johor bahru","johor bahru":"johor bahru","sibu":"sibu","sbw":"sibu"}
    names = "|".join(sorted(airports, key=len, reverse=True))
    match = re.fullmatch(r"(?:please )?(?:(?:find|book|show me) (?:me )?)?(?:a )?(?:flight|fly)(?: from ("+names+r"))? to ("+names+r")(?: from ("+names+r"))?[.!?]?", " ".join(prompt.lower().split()))
    if not match or (match[1] and match[3]):
        return []
    origin=airports.get(match[1] or match[3])
    destination=airports[match[2]]
    def matches(row):
        start, arrow, end = row["title"].lower().partition("→")
        return arrow and end.strip()==destination and (not origin or start.strip()==origin)
    return [r for r in rows if matches(r)]

def model_preferences(memory):
    """Label preferences clearly: "name" is the companion's name, not the user's."""
    prefs={"companion_name":memory.get("name") or "Pip","prefers_mild_food":bool(memory.get("mild")),
           "usual_budget_rm":round(memory["budget"]/100,2) if memory.get("budget") else None}
    if memory.get("user_selected_area"):prefs["user_area"]=memory["user_selected_area"]
    return prefs

OFFLINE_NOTE="ILMU did not respond in time, so I matched the demo catalog directly."

def respond(prompt, memory, use_model=None):
    online=bool(os.getenv("KAWAN_MODEL_URL")) if use_model is None else use_model
    keys=list(WORDS) if online else [k for k,w in WORDS.items() if re.search(w,prompt,re.I)]
    ride_request=bool(re.search(r"\b(ride|taxi|e-hailing|grabcar)\b|\bgrab\s+(?:ride|to)\b|叫车",prompt,re.I))
    if ride_request and not online:
        area=memory.get("user_selected_area")
        return ("Open Grab rides to review the pickup, destination and demo fare."+(" Your selected pickup area is "+area+"." if area else "")),[]
    flight_request=bool(re.search(WORDS["airasia"]+"|airport|飞机|机场",prompt,re.I))
    catalog=[]
    flight_blocked=False
    for k in keys:
        rows=offers(k)
        if k=="airasia":
            rows=flight_rows(prompt,rows)
            flight_blocked=flight_request and not rows
        if k=="grab" and (memory["mild"] or re.search(r"not spicy|no spicy|不辣|tak pedas",prompt,re.I)):
            rows=[r for r in rows if "mild" in r["tags"]]
        catalog.extend(rows)
    if flight_blocked or ride_request:
        catalog=[]
    caution="No matching bookable flight is available in this demo. The flight catalog has no verified dates or departure times."
    if online:
        instruction="""You are Kawan, a Malaysian personal companion. preferences.companion_name is YOUR name; never call the user by it. Reply in the user's language. Return one JSON object with answer (one short sentence, ideally under 25 words, with the answer or next action first) and selections (array of {provider,id}). For a trip, outing, or multi-step goal, decompose it into an ordered tasks array of {time,action}, covering preparation, transport, meals, weather if relevant and schedule dependencies. Label estimated times and unknown weather. Only catalog selections can be purchased. Answer non-shopping questions normally with empty selections. Do not repeat the request or list the same tasks and prices in the answer. Mention one essential assumption or ask one necessary question. For travel preserve departure, destination, local date and time. Distinguish going to the airport from booking a ticket. Ask for a pickup location if needed. Explain what can be planned when inventory is unavailable. Only select exact offers matching an explicit purchase or product lookup. If uncertain or incompatible use []. Do not invent availability, prices, bookings, confirmations, actual traffic or schedules. An empty catalog permits advice only. No operation has been executed."""
        try:
            result=remote("model","/chat/completions",{"model":os.environ["KAWAN_MODEL_NAME"],"messages":[
                {"role":"system","content":instruction},{"role":"user","content":json.dumps(dict(request=prompt,local_time=datetime.now(timezone(timedelta(hours=8))).isoformat(),preferences=model_preferences(memory),catalog=catalog),ensure_ascii=False)}],
                "response_format":{"type":"json_object"},"stream":False})
            content=result["choices"][0]["message"]["content"]
            if isinstance(content,list):
                content="".join(x.get("text","") for x in content if isinstance(x,dict))
            raw=re.sub(r"^\s*`{3}(?:json)?\s*|\s*`{3}\s*$","",content,flags=re.I).strip()
            if raw and raw[0] not in "{[":
                if flight_blocked:return caution,[]
                return raw[:4500]+"\n\nAdvice only. No verified order was prepared.",[]
            reply=json.loads(raw)
            answer=reply.get("answer") or reply.get("message")
            choices=reply.get("selections") or []
            if not isinstance(answer,str) or not answer.strip() or not isinstance(choices,list):
                raise ValueError
            tasks=reply.get("tasks")
            if isinstance(tasks,list):
                steps=[str(t.get("time") or "To arrange")+"   "+t["action"] for t in tasks[:6] if isinstance(t,dict) and isinstance(t.get("action"),str)]
                if steps:answer+="\n\n"+"\n".join(steps)
            lookup={(r["provider"],r["id"]):r for r in catalog}
            aliases={"grabfood":"grab","grab food":"grab","air asia":"airasia"}
            items=[]
            if not flight_blocked:
                for selection in choices:
                    service=str(selection["provider"]).strip().lower()
                    item=lookup[(aliases.get(service,service),str(selection["id"]).strip())]
                    if item not in items:items.append(item)
            if len({r["provider"] for r in items})!=len(items):
                raise ValueError
            routes=[r for r in catalog if r["provider"]=="airasia"]
            if not items and not flight_blocked and len(routes)==1:
                # An explicit route lookup with exactly one verified sample should stay payable.
                items=[routes[0]]
                answer=answer.strip()+"\n\nThe demo has one matching route: "+routes[0]["title"]+". Review it below before paying."
        except OSError as err:  # includes HTTPError and timeouts
            print("ILMU unavailable, using catalog fallback:",type(err).__name__,flush=True)
            answer,items=respond(prompt,memory,use_model=False)
            return answer+"\n\n"+OFFLINE_NOTE,items
        except (ValueError,KeyError,TypeError,IndexError,AttributeError) as err:
            print("Planner response failed catalog/schema validation:",type(err).__name__,flush=True)
            if flight_blocked:return caution,[]
            if isinstance(err,json.JSONDecodeError):
                # Unreadable output: answer from the catalog. Invalid offer IDs never get substituted.
                answer,items=respond(prompt,memory,use_model=False)
                if items:
                    return answer,items
            return "I could not match the generated response to verified offers. Open the relevant demo service below to choose an item. No order was placed.",[]
        if flight_blocked:
            answer=answer.strip()+"\n\n"+caution
    else:
        if flight_blocked:
            return caution,[]
        if not keys:
            return "Try asking for a meal, shopping item or flight from the demo catalog.",[]
        items=[]
        for k in keys:
            rows=[r for r in catalog if r["provider"]==k]
            if not rows:
                return "No matching offer is available for this request.",[]
            rows.sort(key=lambda r:(-len(terms(prompt)&terms(r["tags"]+" "+r["title"])),r["amount"]))
            items.append(rows[0])
        answer="Here are the matching demo offers for your review."
    cap=re.search(r"RM\s*(\d+(?:\.\d{1,2})?)",prompt,re.I)
    limit=int(Decimal(cap[1])*100) if cap else memory["budget"] or None
    total=sum(r["amount"] for r in items)
    if limit is not None and total>limit:
        raise ValueError(f"The selected plan costs RM {total/100:.2f}, above your RM {limit/100:.2f} budget.")
    return answer,items

