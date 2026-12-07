"""Anonymous usage evidence: who tried Kawan, what they asked for, and whether it helped.

Visitors are stored only as the same salted hash the app already uses for hosted profiles.
No prompt text is stored here; comments are only what users type into the feedback box.
"""
import time
import database

KINDS = ("visit", "plan", "order", "reminder")

def init():
    with database.transaction("insights") as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS events(visitor TEXT, kind TEXT, detail TEXT, ts INTEGER);
        CREATE INDEX IF NOT EXISTS events_kind ON events(kind, ts);
        CREATE TABLE IF NOT EXISTS feedback(plan_id TEXT, visitor TEXT, rating INTEGER, comment TEXT, ts INTEGER,
                                            PRIMARY KEY(plan_id, visitor));
        """)

def who():
    return database.visitor.get() or "local"

def log(kind, detail=""):
    """Best effort: analytics must never break planning or checkout."""
    try:
        with database.transaction("insights") as db:
            db.execute("INSERT INTO events VALUES(?,?,?,?)", (who(), kind, str(detail)[:40], int(time.time())))
    except Exception:
        pass

def rate(plan_id, rating, comment=""):
    if rating not in (1, -1):
        raise ValueError("Rating must be 1 or -1.")
    if not isinstance(comment, str) or len(comment) > 500:
        raise ValueError("Keep feedback under 500 characters.")
    with database.transaction("insights") as db:
        db.execute("INSERT OR REPLACE INTO feedback VALUES(?,?,?,?,?)",
                   (plan_id, who(), rating, " ".join(comment.split()), int(time.time())))
    return {"saved": True}

def ratings():
    try:
        with database.transaction("insights") as db:
            return {r[0]: r[1] for r in db.execute("SELECT plan_id, rating FROM feedback WHERE visitor=?", (who(),))}
    except Exception:
        return {}

def summary():
    with database.transaction("insights") as db:
        count = lambda kind: db.execute("SELECT COUNT(*) FROM events WHERE kind=?", (kind,)).fetchone()[0]
        people = lambda kind: db.execute("SELECT COUNT(DISTINCT visitor) FROM events WHERE kind=?", (kind,)).fetchone()[0]
        up, down = db.execute("SELECT COALESCE(SUM(rating=1),0), COALESCE(SUM(rating=-1),0) FROM feedback").fetchone()
        services = {r[0]: r[1] for r in db.execute(
            "SELECT detail, COUNT(*) FROM events WHERE kind='plan' AND detail<>'' GROUP BY detail ORDER BY 2 DESC")}
        days = [dict(day=r[0], plans=r[1], people=r[2]) for r in db.execute(
            "SELECT date(ts,'unixepoch','+8 hours') d, COUNT(*), COUNT(DISTINCT visitor) FROM events "
            "WHERE kind='plan' GROUP BY d ORDER BY d DESC LIMIT 14")]
        comments = [dict(rating=r[0], comment=r[1], ts=r[2]) for r in db.execute(
            "SELECT rating, comment, ts FROM feedback WHERE comment<>'' ORDER BY ts DESC LIMIT 12")]
        return {
            "visitors": people("visit"),
            "active_users": people("plan"),
            "plans": count("plan"),
            "orders": count("order"),
            "reminders": count("reminder"),
            "helpful": up, "not_helpful": down,
            "services": services, "days": days, "comments": comments,
        }
