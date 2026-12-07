"""Grounded examples for airport days and the merchant's demo voucher wallet."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import re
from urllib.request import urlopen
from urllib.parse import urlencode
from providers import offers,remote,base
import os

MYT=timezone(timedelta(hours=8))
AIRPORTS={"Senai Airport":(1.641,103.670),"Sibu Airport":(2.262,111.985),"Penang Airport":(5.297,100.277),"KLIA":(2.746,101.710)}
VOUCHERS=[{"code":"MAKAN2","minimum":1000,"discount":200},{"code":"DINNER3","minimum":1200,"discount":300}]

def one_sentence(text,limit=240):
    """Keep only the model's lead sentence so it never duplicates or truncates the verified timetable."""
    if not isinstance(text,str):return ""
    first=text.strip().split("\n\n")[0].split("\n")[0].strip()
    if first.endswith((":","：")):first=re.sub(r"[^.!?。！？]*[:：]$","",first).strip()
    if len(first)<=limit:return first
    cut=max(first.rfind(mark,0,limit) for mark in (". ","! ","? ","。","！","？"))
    return first[:cut+1].strip() if cut>40 else first[:limit].rsplit(" ",1)[0]+"…"

def reply_language(prompt):
    """Name the reply language explicitly; the model otherwise sometimes guesses wrong."""
    if re.search(r"[\u3400-\u9fff]",prompt):return "Simplified Chinese"
    if re.search(r"\b(?:saya|esok|ke|dari|nak|mahu|makan|lapangan terbang|tolong|pergi|naik)\b",prompt,re.I):return "Bahasa Melayu"
    return "English"

def voucher(item,slot):
    eligible=[v for v in VOUCHERS if item["amount"]>=v["minimum"] and (v["code"]!="DINNER3" or slot=="Dinner")]
    return max(eligible,key=lambda v:v["discount"],default=None)

def forecast(airport,date):
    lat,lon=AIRPORTS[airport]
    query=urlencode(dict(latitude=lat,longitude=lon,daily="precipitation_probability_max,temperature_2m_max",timezone="Asia/Kuala_Lumpur",start_date=date,end_date=date))
    try:
        with urlopen("https://api.open-meteo.com/v1/forecast?"+query,timeout=3) as response:
            daily=json.load(response)["daily"]
        if daily["time"][0]!=date or None in (daily["temperature_2m_max"][0],daily["precipitation_probability_max"][0]):
            raise ValueError()
        return f'Open-Meteo for {airport}: high {daily["temperature_2m_max"][0]} °C, rain probability {daily["precipitation_probability_max"][0]}%.'
    except (OSError,KeyError,ValueError,TypeError,IndexError):
        return f"Forecast unavailable for {airport}. Check local weather before leaving; allow extra time if it rains."

RIDE_WORDS=re.compile(r"\b(?:ride|taxi|cab|e-hailing|grab\s*car|grabcar)\b|\bgrab\b(?!\s*food)|叫车|打车|搭车|\bteksi\b",re.I)
FOOD_WORDS=re.compile(r"grab\s*food|\bfood\b|\bmeal\b|makan|lunch|dinner|breakfast|点餐|外卖",re.I)
ROUTE=[re.compile(p,re.I) for p in (
    r"\bfrom\s+(?P<a>.+?)\s+to\s+(?P<b>.+)",
    r"\bto\s+(?P<b>.+?)\s+from\s+(?P<a>.+)",
    r"\bdari\s+(?P<a>.+?)\s+ke\s+(?P<b>.+)",
    r"从\s*(?P<a>.+?)\s*(?:到|去)\s*(?P<b>.+)",
    r"\b(?:to|ke)\s+(?P<b>.+)",
    r"(?:到|去)\s*(?P<b>.+)")]
TAIL=re.compile(r"(?:\s+(?:at|by|around|before|tomorrow|today|tonight|now|please|pukul|esok|for|under|below|within|with|using|via|naik|dengan|rm\s*\d+)\b.*|\s+rm\s*\d.*|[，,。.!?？！].*|(?:明天|今天|今晚|现在|马上|预算).*)$",re.I)

def _place(text):
    text=TAIL.sub("",text or "")
    vehicle=r"(?:\b(?:grab\s*car|grabcar|grab|taxi|cab|teksi|ride)\b|叫车|打车|搭车|坐车)"
    text=re.sub(r"^(?:"+vehicle+r"\s*)+|(?:\s*"+vehicle+r")+$","",text.strip(),flags=re.I).strip(" '\"")
    text=re.sub(r"^(?:the|my)\s+","",text,flags=re.I)
    return " ".join(text.split())[:100]

def ride_plan(prompt,memory):
    """Turn "Grab from UTM to JB Sentral" into a payable demo ride, or ask for the missing place."""
    if not RIDE_WORDS.search(prompt) or FOOD_WORDS.search(prompt):return None
    pickup=destination=""
    for pattern in ROUTE:
        found=pattern.search(prompt)
        if found:
            groups=found.groupdict()
            pickup=_place(groups.get("a")); destination=_place(groups.get("b"))
            break
    if not pickup and re.search(r"airport|机场|lapangan terbang",prompt,re.I):
        return None  # The airport-day planner owns open-ended airport trips.
    pickup=pickup or memory.get("user_selected_area") or ""
    if not destination:
        hint=" Your pickup is "+pickup+"." if pickup else ""
        return "Where are you going? Try “Grab from UTM to JB Sentral”, or open Book a Grab."+hint,[]
    if not pickup:
        return f"Where should the driver pick you up for {destination}? Try “Grab from UTM to {destination}”, or set your area with Choose area.",[]
    if pickup.casefold()==destination.casefold():
        return "Pickup and destination are the same place. Where are you heading?",[]
    big=re.search(r"six|\b6\b|family|group|luggage|friends|六人|大车",prompt,re.I)
    ride=dict(next(r for r in offers("ride") if r["id"]==("r2" if big else "r1")))
    ride["details"]={"pickup":pickup,"destination":destination}
    answer=f"{ride['title']} from {pickup} to {destination} at a fixed demo fare of RM {ride['amount']/100:.2f}. Check both places before you pay."
    return answer,[ride]

def prepare(prompt,memory,settings=None):
    q=prompt.lower()
    if not settings:
        ride=ride_plan(prompt,memory)
        if ride is not None:
            answer,items=ride
            cap=re.search(r"rm\s*(\d+(?:\.\d{1,2})?)",q)
            limit=int(Decimal(cap[1])*100) if cap else memory.get("budget") or None
            if items and limit is not None and items[0]["amount"]>limit:
                return answer+f"\nThis ride is above your RM {limit/100:.2f} budget, so no checkout was prepared.",[]
            return answer,items
    special_food=re.search(r"voucher|discount|优惠|折扣",q) and re.search(r"grab|food|dinner|晚餐|点餐",q)
    airport_day=bool(re.search(r"airport|机场|lapangan terbang",q) and not re.search(r"\bflight\b|机票",q))
    if not (airport_day or special_food):return None
    settings=settings or {}
    area=settings.get("pickup") or memory.get("user_selected_area") or "UTM main gate"
    if not isinstance(area,str) or not 0<len(area.strip())<=100:raise ValueError("Enter a pickup landmark.")
    now=datetime.now(MYT)
    date=(now+timedelta(days=1 if "tomorrow" in q or "明天" in q or "esok" in q else 0)).date().isoformat()
    meals=offers("grab")
    def pick(rows,preferred):
        return dict(next((r for r in rows if r["id"]==preferred),rows[0]))
    def meal(slot,preferred,at,place):
        rows=[r for r in meals if not memory.get("mild") or "mild" in r["tags"]]
        if not rows:raise ValueError("No matching meal is available.")
        item=pick(rows,preferred)
        item["details"]={"slot":slot,"scheduled":at,"delivery":place}
        return item
    if special_food and not airport_day:
        # Use a stable dinner window for this date. A later retry must not create another meal.
        dinner=date+" evening"
        item=meal("Dinner","g3" if "nasi lemak" in q else "g2" if "vegetable" in q or "noodle" in q else "g1",dinner,area)
        deal=voucher(item,"Dinner")
        original=item["amount"]
        if deal:
            item["details"]["voucher"]=deal["code"]
            item["amount"]-=deal["discount"]
        savings=f'{deal["code"]} saves RM {deal["discount"]/100:.2f}' if deal else "No demo voucher qualifies"
        answer=f'Demo dinner · {dinner} MYT at {area} (proposed). {item["title"]}: RM {original/100:.2f}. {savings}. The demo wallet allows one voucher per meal; the best eligible discount was applied.'
        items=[item]
    else:
        default_airport=next((k for k in AIRPORTS if k.split()[0].lower() in q),"Senai Airport")
        airport=settings.get("airport",default_airport)
        if airport not in AIRPORTS:raise ValueError("Choose a supported airport.")
        match=re.search(r"\b(\d{1,2})(?::?(\d{2}))?\s*(am|pm)\b",q)
        clock="14:00"
        if match and 1<=int(match[1])<=12:
            clock=f'{int(match[1])%12+(12 if match[3]=="pm" else 0):02}:{match[2] or "00"}'
        clock=settings.get("departure",clock)
        flight=datetime.fromisoformat(date+"T"+clock).replace(tzinfo=MYT)
        pickup=flight-timedelta(hours=3)
        arrival=flight-timedelta(hours=2)
        breakfast=min(flight.replace(hour=8,minute=0),pickup-timedelta(minutes=45))
        lunch=flight.replace(hour=12,minute=30)
        if lunch>=flight-timedelta(minutes=45):lunch=flight+timedelta(hours=2)
        fmt=lambda t:t.strftime("%Y-%m-%d %H:%M")
        ride=pick(offers("ride"),"r1")
        ride["details"]={"pickup":area,"destination":airport,"scheduled":fmt(pickup),"slot":"Transfer"}
        first=meal("Breakfast","g2",fmt(breakfast),area)
        last=meal("Lunch","g1",fmt(lunch),"Airport food counter" if lunch<flight else "Demo arrival food counter")
        items=[first,ride,last]
        entries=[(breakfast,"Breakfast · "+first["title"]+" at "+area),(pickup,"Grab pickup · "+area+" to "+airport),(arrival,"Arrive at airport · allow time for check-in and security"),(flight,"Target departure · verify against your ticket"),(lunch,"Lunch · "+last["title"]+" at "+last["details"]["delivery"])]
        answer=f"Two meals and a ride to {airport}. The drive is estimated at one hour.\n\n"+forecast(airport,date)+"\n\n"+"\n".join(fmt(t)+"   "+s for t,s in sorted(entries))+"\n\nApproval reserves two meals and one ride in the sandbox. Your flight ticket is separate."
        ride["details"]["departure"]=clock
    cap=re.search(r"rm\s*(\d+(?:\.\d{1,2})?)",q)
    limit=int(Decimal(cap[1])*100) if cap else memory.get("budget") or None
    if limit is not None and sum(i["amount"] for i in items)>limit:
        return answer+"\nThis plan exceeds your budget; no checkout was prepared.",[]
    if base("model"):
        try:
            result=remote("model","/chat/completions",{"model":os.environ["KAWAN_MODEL_NAME"],"stream":False,"messages":[
                {"role":"system","content":"You are Kawan. Summarize this verified draft in "+reply_language(prompt)+" in ONE sentence under 25 words. Mention the most important assumption. Do not list times, steps or prices: the app already shows the timetable. Never claim completion, invent availability, alter prices or times, or assert access to a real user account. Reply as plain text."},
                {"role":"user","content":json.dumps({"request":prompt,"verified_plan":answer},ensure_ascii=False)}]})
            note=one_sentence(result["choices"][0]["message"]["content"])
            if note:answer=note+"\n\n"+answer
        except (OSError,ValueError,IndexError,KeyError,TypeError):
            answer+="\nPrepared from the demo catalog while ILMU was unavailable."
    return answer,items

