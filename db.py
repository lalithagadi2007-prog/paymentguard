"""SQLite storage. Email bodies are never saved."""
import json, os, sqlite3
from datetime import datetime
import streamlit as st

DB = "paymentguard.db"
FIELDS = ["name", "email", "domain", "beneficiary", "account", "ifsc"]

def secret(name):
    """Read from the environment or .streamlit/secrets.toml."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        return st.secrets.get(name)
    except FileNotFoundError:
        return None

def q(sql, args=()):
    url = secret("DATABASE_URL")  # PostgreSQL when set, otherwise local SQLite
    if url:
        import psycopg2, psycopg2.extras
        con = psycopg2.connect(url, cursor_factory=psycopg2.extras.RealDictCursor)
        sql = sql.replace("?", "%s").replace("id INTEGER PRIMARY KEY", "id SERIAL PRIMARY KEY")
    else:
        con = sqlite3.connect(DB)
        con.row_factory = sqlite3.Row
    try:
        with con:
            cur = con.cursor()
            cur.execute(sql, args)
            return [dict(r) for r in cur.fetchall()] if cur.description else []
    finally:
        con.close()

def now():
    return datetime.now().isoformat(sep=" ", timespec="seconds")

def init():
    q("CREATE TABLE IF NOT EXISTS suppliers(id INTEGER PRIMARY KEY, name TEXT UNIQUE, email TEXT, domain TEXT, beneficiary TEXT, account TEXT, ifsc TEXT, status TEXT, verified_on TEXT)")
    q("CREATE TABLE IF NOT EXISTS history(hash TEXT PRIMARY KEY, at TEXT, subject TEXT, supplier TEXT, score INT, level TEXT, changed INT, alerts TEXT)")
    q("CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, supplier_id INT, data TEXT, source TEXT, requester TEXT, created TEXT, status TEXT DEFAULT 'Pending', reviewer TEXT, decided TEXT, reason TEXT)")
    if not q("SELECT 1 FROM suppliers"):
        for row in [("Northwind Supplies", "accounts@northwind-supplies.example", "northwind-supplies.example", "Northwind Supplies Pvt Ltd", "123456789012", "HDFC0001234"),
                    ("Blue River Packaging", "billing@blueriver.example", "blueriver.example", "Blue River Packaging LLP", "998877665544", "ICIC0004321")]:
            q("INSERT INTO suppliers(name,email,domain,beneficiary,account,ifsc,status,verified_on) VALUES(?,?,?,?,?,?,'Verified',?)", (*row, now()[:10]))

def request_change(supplier_id, data, source, user):
    """Every supplier add/change waits here for a second person."""
    blob = json.dumps({k: data[k] for k in FIELDS}, sort_keys=True)
    if not q("SELECT 1 FROM requests WHERE status='Pending' AND data=?", (blob,)):
        q("INSERT INTO requests(supplier_id,data,source,requester,created) VALUES(?,?,?,?,?)", (supplier_id, blob, source, user, now()))

def decide(rid, approve, reviewer, role, reason):
    r = q("SELECT * FROM requests WHERE id=? AND status='Pending'", (rid,))
    if not r:
        raise ValueError("Request is no longer pending.")
    r = r[0]
    if role != "Approver" or reviewer == r["requester"]:
        raise ValueError("Only an Approver who did not raise the request can decide it.")
    if not reason.strip():
        raise ValueError("A reason is required.")
    if approve:
        d = json.loads(r["data"])
        vals = [d[k] for k in FIELDS] + [now()[:10]]
        if r["supplier_id"]:
            q("UPDATE suppliers SET name=?,email=?,domain=?,beneficiary=?,account=?,ifsc=?,status='Verified',verified_on=? WHERE id=?", (*vals, r["supplier_id"]))
        else:
            q("INSERT INTO suppliers(name,email,domain,beneficiary,account,ifsc,verified_on,status) VALUES(?,?,?,?,?,?,?,'Verified')", vals)
    q("UPDATE requests SET status=?,reviewer=?,decided=?,reason=? WHERE id=?", ("Approved" if approve else "Rejected", reviewer, now(), reason.strip(), rid))
