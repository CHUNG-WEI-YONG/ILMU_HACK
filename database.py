import os
import sqlite3
from contextvars import ContextVar
from pathlib import Path
from contextlib import contextmanager

DATA = Path(os.getenv("KAWAN_DATA", Path(__file__).resolve().parent / "data"))
visitor = ContextVar("visitor", default="")

@contextmanager
def transaction(name="companion"):
    folder = DATA / "visitors" / visitor.get() if visitor.get() and name=="companion" else DATA
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / (name + ".sqlite3"), timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    finally:
        conn.close()

def init():
    with transaction() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY, name TEXT, mild INTEGER, budget INTEGER);
        INSERT OR IGNORE INTO memory VALUES(1,'Pip',0,0);
        CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY,prompt TEXT,items TEXT,total INTEGER,status TEXT);
        CREATE TABLE IF NOT EXISTS intents(id TEXT PRIMARY KEY, prompt TEXT, plan_id TEXT);
        CREATE TABLE IF NOT EXISTS planning_errors(id TEXT PRIMARY KEY, message TEXT);
        CREATE TABLE IF NOT EXISTS responses(id TEXT PRIMARY KEY, answer TEXT);
        CREATE TABLE IF NOT EXISTS reminder_plans(id TEXT PRIMARY KEY, details TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS checkins(id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS operations(id TEXT PRIMARY KEY,provider TEXT,base TEXT,payload TEXT,result TEXT);
        """)
    with transaction("sandbox") as db:
        db.execute("CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, provider TEXT, payload TEXT, status TEXT, reference TEXT, secret TEXT)")

