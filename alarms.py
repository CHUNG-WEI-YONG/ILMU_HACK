"""Persistent Malaysian-time reminders with foreground delivery and optional Web Push."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
from datetime import datetime,timedelta
import database
from workflows import MYT

def init():
    with database.transaction("reminders") as db:
        db.executescript("""CREATE TABLE IF NOT EXISTS alarms(id TEXT PRIMARY KEY, owner TEXT, due INTEGER, title TEXT, state TEXT);
        CREATE INDEX IF NOT EXISTS alarm_due ON alarms(state,due);
        CREATE TABLE IF NOT EXISTS subs(owner TEXT PRIMARY KEY, subscription TEXT);""")

def owner():
    return database.visitor.get() or "local"

REMINDER = re.compile(r"\b(?:alarms?|timers?|remind\s+me|reminders?|wake me up|notify me|alert me|ingatkan(?: saya| aku)?|penggera)\b|闹钟|鬧鐘|提醒|叫醒我",re.I)
DAY = re.compile(r"\b(?:day after tomorrow|tomorrow|today|tonight|esok|hari ini|lusa|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\d{4}-\d{2}-\d{2}|后天|明天|今晚|今天",re.I)
PERIOD = re.compile(r"\b(?:in the |this )?(?:morning|afternoon|evening|night)\b|\b(?:pagi|petang|malam|tengah hari|tonight)\b|早上|上午|下午|晚上|今晚|中午|凌晨",re.I)
RELATIVE = re.compile(r"\b(?:in|after|for|dalam)\s+(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|jam|minit|saat)\b|(\d+)\s*(分钟|小时|秒)(?:以)?后",re.I)
CLOCK = re.compile(r"(?<![\w:])(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?(?:\s*o['’]?clock)?(?![\w:])",re.I)
SPOKEN_NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
NUMBER_WORD = "|".join(SPOKEN_NUMBERS)
SPOKEN_TIME = re.compile(r"\b("+NUMBER_WORD+r")(?=\s*(?:o['’]?clock|a\.?m\b|p\.?m\b|minutes?\b|hours?\b|seconds?\b))|(?<=\bat )("+NUMBER_WORD+r")\b",re.I)
CN_CLOCK = re.compile(r"([零〇一二两三四五六七八九十\d]{1,3})[点點时時](半|[零〇一二三四五六七八九十\d]{1,3}分?)?")
CN_DIGITS = "零一二三四五六七八九"

def cn_number(value):
    value=value.replace("两","二").replace("〇","零").rstrip("分")
    if value.isdigit():return int(value)
    if "十" in value:
        tens,units=value.split("十",1)
        return (CN_DIGITS.find(tens) if tens else 1)*10+(CN_DIGITS.find(units) if units else 0)
    return CN_DIGITS.find(value)

def purpose(text):
    text=REMINDER.sub(" ",text)
    text=re.sub(r"(?i)^\s*(?:(?:please|can you|could you|help me|i want (?:you )?to|set(?:ting| up)?|create|add|schedule|an?|the|my|for me|for|to|at|on|called|named|pukul|pada|tolong|tetapkan|untuk)\b[\s,:-]*|[，。,:：\s-]+|帮我|请|设(?:置)?(?:一个)?|定(?:个)?|我|在)+","",text.strip())
    text=re.sub(r"(?i)(?:\s+(?:at|on|for|pukul|please)\b|[，,。：:!?？\s-])+$","",text)
    title=" ".join(text.split()) or "Alarm"
    return title[:1].upper()+title[1:]

def proposal(prompt,now=None):
    if not REMINDER.search(prompt):return None
    if re.search(r"\b(?:cancel|delete|remove|list|disable|don't|do not|how (?:to|do|can)|what (?:is|are))\b.{0,45}?(?:alarm|remind|wake me)|(?:取消|删除|不要|怎么).{0,12}(?:闹钟|提醒|叫醒)",prompt,re.I):
        return {"status":"info","message":"Open Reminders to see your saved alarms."}
    if re.search(r"\b(?:daily|weekly|every|recurring|repeat|each day)\b|每天|每周|setiap",prompt,re.I):
        return {"status":"info","message":"Kawan supports one-time reminders. Give me one date and time."}
    now=now or datetime.now(MYT)
    day=DAY.search(prompt)
    date=now.date()
    if day:
        token=day[0].lower()
        weekdays="monday tuesday wednesday thursday friday saturday sunday".split()
        if token in weekdays:
            date+=timedelta(days=(weekdays.index(token)-date.weekday())%7)
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}",token):
            date=datetime.fromisoformat(token).date()
        elif token in ("tomorrow","esok","明天"):date+=timedelta(days=1)
        elif token in ("day after tomorrow","lusa","后天"):date+=timedelta(days=2)
    period=PERIOD.search(prompt)
    cleaned=PERIOD.sub(" ",DAY.sub(" ",prompt))
    cleaned=SPOKEN_TIME.sub(lambda m:str(SPOKEN_NUMBERS.index(m[0].lower())),cleaned)
    cleaned=re.sub(r"\b(\d{1,2})([0-5]\d)(?=\s*(?:am|pm)\b)",r"\1:\2",cleaned,flags=re.I)
    relative=RELATIVE.search(cleaned)
    spec={"status":"needs_time","date":date.isoformat()}
    due=None
    if relative:
        value=int(relative[1] or relative[3])
        unit=(relative[2] or relative[4]).lower()
        seconds=value*(3600 if unit.startswith(("h","jam","小时")) else 1 if unit.startswith(("s","秒")) else 60)
        due=now+timedelta(seconds=seconds) if 0<seconds<366*86400 else None
        cleaned=RELATIVE.sub(" ",cleaned,count=1)
    else:
        chinese=CN_CLOCK.search(cleaned)
        named=re.search(r"\b(noon|midnight)\b",cleaned,re.I)
        matches=[]
        for match in CLOCK.finditer(cleaned):
            before=cleaned[:match.start()]
            after=cleaned[match.end():].strip()
            next_to_period=any(tag and re.search(re.escape(tag[0])+r"\s*"+re.escape(match[0].strip())+r"\b",prompt,re.I)
                               for tag in (day,period))
            if (match[2] or match[3] or "clock" in match[0].lower() or next_to_period
                or re.search(r"\b(?:at|pukul|jam|alarm|reminder)\s*$",before,re.I)
                or re.search(r"\bfor\s*$",before,re.I) and (not after or re.match(r"^(?:to|for|please)\b",after,re.I))):
                matches.append(match)
        if chinese or named or len(matches)==1:
            m=chinese or named or matches[0]
            cleaned=cleaned[:m.start()]+" "+cleaned[m.end():]
            meridiem=None
            if chinese:
                hour=cn_number(m[1]); minute=30 if m[2]=="半" else cn_number(m[2]) if m[2] else 0
            elif named:
                hour=12 if m[1].lower()=="noon" else 0;minute=0
            else:
                hour=int(m[1]);minute=int(m[2] or 0)
                if m[3]:meridiem=m[3].lower()[0]
            if meridiem is None and period:
                meridiem="a" if re.search(r"morning|pagi|早上|上午|凌晨",period[0],re.I) else "p"
            if 0<=hour<24 and 0<=minute<60 and (not meridiem or 1<=hour<=12):
                bare=not meridiem and not named and not (not chinese and m[2]) and 1<=hour<=12
                hours=[hour%12+(12 if meridiem=="p" else 0)] if meridiem else [hour]
                if bare and (not day or date==now.date()):hours=sorted({hour%12,hour%12+12})
                candidates=[datetime.combine(date,now.time(),MYT).replace(hour=h,minute=minute,second=0,microsecond=0) for h in hours]
                if not day:candidates += [d+timedelta(days=1) for d in candidates]
                due=next((d for d in candidates if d>now),None)
                if bare:spec["inferred"]=True
    spec["title"]=purpose(cleaned)
    if spec["title"]=="Alarm" and re.search(r"wake me up|叫醒我",prompt,re.I):spec["title"]="Wake up"
    # Leave unsupported calendar expressions for inline clarification.
    if re.search(r"\b(?:next (?:week|month|year)|yesterday|jan(?:uary)?|feb(?:ruary)?|march|apr(?:il)?|may \d|june|july|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b|\d{1,2}/\d{1,2}|下周|下个月|昨天",cleaned,re.I):
        due=None
    if due and now<due<now+timedelta(days=366):
        spec.update(status="saved",due=int(due.timestamp()),date=due.date().isoformat())
    return spec

def add(date,title,db=None):
    due=datetime.fromisoformat(date)
    if due.tzinfo is None:due=due.replace(tzinfo=MYT)
    stamp=int(due.timestamp())
    if not time.time()<stamp<time.time()+366*86400:raise ValueError("Choose a future time within one year.")
    if not isinstance(title,str) or not 1<=len(title.strip())<=800:raise ValueError("Enter a reminder title.")
    ident=hashlib.sha256(f"{owner()}|{stamp}|{title.strip()}".encode()).hexdigest()[:28]
    row=(ident,owner(),stamp,title.strip(),"pending")
    if db is None:
        with database.transaction("reminders") as conn:
            conn.execute("INSERT OR IGNORE INTO alarms VALUES(?,?,?,?,?)",row)
    else:
        db.execute("INSERT OR IGNORE INTO reminder_store.alarms VALUES(?,?,?,?,?)",row)
    return ident

def listing():
    with database.transaction("reminders") as db:
        return [dict(r) for r in db.execute("SELECT id,due,title,state FROM alarms WHERE owner=? ORDER BY due DESC LIMIT 100",(owner(),))]

def claim_due():
    with database.transaction("reminders") as db:
        rows=db.execute("SELECT id,title FROM alarms WHERE owner=? AND state IN ('pending','open app') AND due<=?",(owner(),int(time.time()))).fetchall()
        db.executemany("UPDATE alarms SET state='delivered' WHERE id=?",[(r[0],) for r in rows])
        return [dict(r) for r in rows]

def push_key():
    try:
        from pywebpush import webpush
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import serialization as s
    except ImportError:return ""
    file=database.DATA/"push-key.pem"
    if not file.exists():
        key=ec.generate_private_key(ec.SECP256R1())
        with file.open("xb") as f:f.write(key.private_bytes(s.Encoding.PEM,s.PrivateFormat.PKCS8,s.NoEncryption()))
    key=s.load_pem_private_key(file.read_bytes(),password=None)
    raw=key.public_key().public_bytes(s.Encoding.X962,s.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")

def subscribe(data):
    endpoint=data.get("endpoint","")
    u=urlsplit(endpoint)
    hosts=("fcm.googleapis.com","updates.push.services.mozilla.com","push.services.mozilla.com","notify.windows.com","push.apple.com")
    if u.scheme!="https" or u.port not in (None,443) or u.username or u.password or not any(u.hostname==h or (u.hostname or "").endswith("."+h) for h in hosts):
        raise ValueError("This browser push provider is unsupported.")
    keys=data.get("keys",{})
    if not all(re.fullmatch(r"[A-Za-z0-9_-]{16,128}={0,2}",str(keys.get(k,""))) for k in ("auth","p256dh")):
        raise ValueError("Invalid push subscription.")
    with database.transaction("reminders") as db:
        db.execute("INSERT OR REPLACE INTO subs VALUES(?,?)",(owner(),json.dumps(dict(endpoint=endpoint,keys=keys))))

def send_due():
    from pywebpush import webpush
    with database.transaction("reminders") as db:
        row=db.execute("SELECT a.id,a.title,s.subscription FROM alarms a JOIN subs s ON s.owner=a.owner WHERE a.state='pending' AND a.due<=? ORDER BY due LIMIT 1",(int(time.time()),)).fetchone()
        if not row:return
        db.execute("UPDATE alarms SET state='sending' WHERE id=?",(row[0],))
    state="delivered"
    try:
        webpush(subscription_info=json.loads(row[2]),data=json.dumps({"id":row[0],"title":row[1]}),vapid_private_key=str(database.DATA/"push-key.pem"),vapid_claims={"sub":os.getenv("KAWAN_PUSH_CONTACT","mailto:demo@example.org")},ttl=300,timeout=8)
    except Exception:
        state="open app"
    with database.transaction("reminders") as db:
        db.execute("UPDATE alarms SET state=? WHERE id=?",(state,row[0]))

def worker(stop):
    while not stop.wait(2):
        try:send_due()
        except Exception:pass

