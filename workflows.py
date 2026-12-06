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

def prepare(prompt,memory,settings=None):
    q=prompt.lower()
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
                {"role":"system","content":"You are Kawan. Summarize this verified draft in the user's language in one sentence under 25 words. Mention the most important assumption. Keep the timetable and itemized prices in the details. Never claim completion, invent availability, alter prices or times, or assert access to a real user account. Reply as plain text."},
                {"role":"user","content":json.dumps({"request":prompt,"verified_plan":answer},ensure_ascii=False)}]})
            note=result["choices"][0]["message"]["content"]
            if isinstance(note,str) and note.strip():answer=note.strip()[:700]+"\n\n"+answer
        except (OSError,ValueError,IndexError,KeyError,TypeError):
            answer+="\nPrepared from the demo catalog while ILMU was unavailable."
    return answer,items

