"""Direct-to-Neon January research recorder. No order endpoints or filesystem state.

One durable claim per phase; a crashed/ambiguous attempt is never retried.
Exit is separately scheduled, and requires an intact committed entry.
"""
import argparse
from datetime import date, timedelta
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import prospective_capture_v19 as c
from . import prospective_validation_v21 as v
from .portfolio import time

SHA=v.MANIFEST_SHA
ENTRY=("bars","pre_quote","decisions","decision_commit","entry_quote")
EXIT=("exit_quote","labels")
DSN_KEY="SUPREME_RESEARCH_DATABASE_URL"

def planned(t):
    return t.astimezone(c.NY).date().isoformat() in c.MANIFEST["sessions"] and t in c.slots(t.astimezone(c.NY).date())

def phase_target(t,phase):
    if not planned(t) or phase not in ("entry","exit"):raise ValueError("Outside frozen schedule")
    return t if phase=="entry" else t+timedelta(minutes=31)

def window(t,phase,now):
    target=phase_target(t,phase)
    return target-timedelta(minutes=2)<=now<target-timedelta(seconds=15 if phase=="entry" else 3)

def scheduled(now):
    day=now.astimezone(c.NY).date()
    if day.isoformat() not in c.MANIFEST["sessions"]:return None
    for t in c.slots(day):
        for phase in ("entry","exit"):
            if window(t,phase,now):return t,phase
    return None

class Store:
    """Explicit dedicated DSN; autocommit ensures acknowledged inserts are durable.
    Never connect using the production DATABASE_URL or dump credentials.
    """
    def __init__(self,conn):
        self.conn=conn
        row=conn.execute("SELECT current_database(), clock_timestamp(), EXISTS(SELECT 1 FROM supreme.research_results_v3 WHERE run_id='prospective_evaluation_plan_v21' AND metrics->>'spec_sha256'=%s AND NOT promotion_eligible)",(v.SPEC_SHA,)).fetchone()
        if row[0]!="supreme_research" or not row[2]:raise RuntimeError("Wrong database or frozen plan missing")
        self.clock()
    def clock(self):
        before=c.now(); db=self.conn.execute("SELECT clock_timestamp()").fetchone()[0];after=c.now()
        if not before-timedelta(seconds=1)<=db<=after+timedelta(seconds=1) or after-before>timedelta(seconds=2):
            raise RuntimeError("Database clock/latency check failed")
        return db
    def claim(self,t,phase):
        if not window(t,phase,c.now()) or not window(t,phase,self.clock()):return False
        row=self.conn.execute("""INSERT INTO supreme.prospective_v22_claims(manifest_sha256,slot_at,phase)
            VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING claimed_at""",(SHA,t,phase)).fetchone()
        return row is not None
    def put(self,t,phase,kind,raw):
        if not planned(t) or kind not in (ENTRY if phase=="entry" else EXIT if phase=="exit" else ()):
            raise ValueError("Unexpected event")
        encoded=json.dumps(raw,sort_keys=True,separators=(",",":"),allow_nan=False)
        if len(encoded.encode())>2_100_000:raise ValueError("Evidence too large")
        sha=v.DIGEST(raw)
        row=self.conn.execute("""INSERT INTO supreme.prospective_v22_events(manifest_sha256,slot_at,phase,kind,payload_sha256,payload)
            VALUES(%s,%s,%s,%s,%s,%s::jsonb) RETURNING recorded_at""",(SHA,t,phase,kind,sha,encoded)).fetchone()
        if row is None:raise RuntimeError("Missing durable acknowledgement")
        return row[0]
    def attempted(self,t):
        return bool(self.conn.execute("SELECT EXISTS(SELECT 1 FROM supreme.prospective_v22_claims WHERE manifest_sha256=%s AND slot_at=%s)",(SHA,t)).fetchone()[0])
    def load(self,t):
        rows=self.conn.execute("""SELECT kind,payload_sha256,payload,recorded_at FROM supreme.prospective_v22_events
            WHERE manifest_sha256=%s AND slot_at=%s""",(SHA,t)).fetchall()
        raw={};stamps={}
        for kind,sha,payload,at in rows:
            if v.DIGEST(payload)!=sha:raise ValueError("Database payload hash mismatch")
            raw[kind]=payload;stamps[kind]=at
        verify_db(t,raw,stamps,c.now())
        return raw

def verify_db(t,raw,stamps,asof):
    # Server timestamps are separate from local receipt timestamps.
    for kind in raw:
        at=stamps[kind]
        if at>asof+timedelta(seconds=1):raise ValueError("Future database receipt")
        key={"bars":"available_at","pre_quote":"available_at","entry_quote":"available_at",
             "exit_quote":"available_at","decisions":"persist_started_at","decision_commit":"committed_at"}.get(kind)
        if key and at<time(raw[kind][key])-timedelta(seconds=1):raise ValueError("Database receipt predates local receipt")
    if "labels" in raw and stamps["labels"]<time(raw["labels"][0]["outcome"]["label_at"])-timedelta(seconds=1):
        raise ValueError("Database label predates computation")
    ordered=[stamps[k] for k in ENTRY+EXIT if k in stamps]
    if ordered!=sorted(ordered):raise ValueError("Database event order mismatch")
    if "decision_commit" in stamps and stamps["decision_commit"]>=t+timedelta(seconds=57):
        raise ValueError("Late database commitment")
    if "entry_quote" in raw and stamps["decision_commit"]>=time(raw["entry_quote"]["requested_at"]):
        raise ValueError("Entry request predates database commitment")
    return v.replay(t,raw,asof)

def connect():
    dsn=os.environ.get(DSN_KEY)
    if not dsn:raise RuntimeError("Dedicated research connection missing")
    # No credential/connection strings printed even on failure.
    import psycopg
    return psycopg.connect(dsn,sslmode="require",connect_timeout=8,autocommit=True,
                           options="-c statement_timeout=5000 -c lock_timeout=2000")

def entry(store,t):
    if not store.claim(t,"entry"):return "not_claimed"
    c.wait_until(t-timedelta(seconds=15))
    b=c.download("bars",t);store.put(t,"entry","bars",b)
    c.wait_until(t-timedelta(seconds=3))
    if c.now()>=t:return "partial_late_bars"
    q=c.download("quotes",t);store.put(t,"entry","pre_quote",q)
    c.wait_until(t)
    ds=c.build_decisions(t,b,q)
    if c.now()>=t+timedelta(seconds=50):return "partial_late_decision"
    store.put(t,"entry","decisions",dict(persist_started_at=c.stamp(c.now()),decisions=ds))
    committed=c.now()
    if committed>=t+timedelta(seconds=57):return "partial_late_commit"
    store.put(t,"entry","decision_commit",dict(committed_at=c.stamp(committed),decisions_sha256=v.DIGEST(ds)))
    if c.now()>=t+timedelta(seconds=57):return "partial_late_ack"
    a=t+timedelta(minutes=1);c.wait_until(a-timedelta(seconds=3))
    if c.now()>=a:return "partial_late_entry"
    e=c.download("quotes",a);store.put(t,"entry","entry_quote",e)
    return "entry_recorded"

def exit_phase(store,t):
    # Check evidence before claim; the entry phase is never restarted.
    raw=store.load(t)
    if not set(ENTRY)<=raw.keys():return "missing_entry"
    if not store.claim(t,"exit"):return "not_claimed"
    z=t+timedelta(minutes=31);c.wait_until(z-timedelta(seconds=3))
    if c.now()>=z:return "partial_late_exit"
    q=c.download("quotes",z);store.put(t,"exit","exit_quote",q)
    c.wait_until(z+timedelta(seconds=1))
    y=c.build_labels(t,raw["decisions"]["decisions"],raw["entry_quote"],q,c.now())
    store.put(t,"exit","labels",y)
    return "references_recorded"

def audit(store,asof,evaluate=False):
    # Read only the frozen slot keys; temporary materialization is disposable.
    # Neither this nor V21 reads November–December.
    if evaluate and asof<v.CLOSE:raise ValueError("Evaluation still locked")
    with TemporaryDirectory(prefix="supreme-v22-replay-") as tmp:
        root=Path(tmp)
        claims=0; evidence_slots=0
        for day in v.DATES:
            for t in c.slots(date.fromisoformat(day)):
                if asof<t+timedelta(minutes=33):continue
                raw=store.load(t)
                if not raw and not store.attempted(t):continue
                path=root/day/t.astimezone(c.NY).strftime("%H%M")
                path.mkdir(parents=True)
                plan=path.parent/"plan.json"
                if not plan.exists():c.save_once(plan,v.PLAN)
                for k,p in raw.items():c.save_once(path/(k+".json"),p)
                claims+=1; evidence_slots+=bool(raw)
        archive,_=v.snapshot(root,asof)
        return v.evaluate(root,asof) if evaluate else dict(archive["audit"],evidence_slots=evidence_slots,attempted_slots=claims,archive_sha256=archive["audit_sha256"])

def main():
    p=argparse.ArgumentParser();p.add_argument("--plan",action="store_true");p.add_argument("--scheduled",action="store_true")
    p.add_argument("--audit",action="store_true");p.add_argument("--evaluate",action="store_true")
    a=p.parse_args()
    if sum((a.plan,a.scheduled,a.audit,a.evaluate))!=1:p.error("Choose exactly one mode")
    if a.plan:
        print(json.dumps(dict(manifest_sha256=SHA,spec_sha256=v.SPEC_SHA,planned_slots=95,planned_phases=190,
                              cron_utc="3,34 15-19 * 1 1-5",actual_fills=False,promotion_eligible=False)));return
    if a.scheduled:
        chosen=scheduled(c.now())
        if chosen is None:print("Outside frozen capture window; no database or provider request");return
        if not all(os.environ.get(k) for k in ("APCA_API_KEY_ID","APCA_API_SECRET_KEY")):
            raise SystemExit("Existing market data credentials missing")
    else:
        if c.now()<c.contract.START or (a.evaluate and c.now()<v.CLOSE):raise SystemExit("Prospective evaluation window not reached")
    try:
        with connect() as conn:
            store=Store(conn)
            if a.scheduled:
                t,phase=chosen;print(entry(store,t) if phase=="entry" else exit_phase(store,t))
            else:print(json.dumps(audit(store,c.now(),a.evaluate),allow_nan=False))
    except Exception as exc:
        # Do not log DSN, raw response or secret-bearing exceptions.
        raise SystemExit("Research recorder stopped safely: "+type(exc).__name__) from None

if __name__=="__main__":main()
