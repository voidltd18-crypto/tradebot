"""Optional existing-computer scheduler for the frozen V22 market-data recorder.

No daemon/cloud deployment, secret storage, or automatic activation. Uses
only the explicit research DSN and existing SIP keys inherited privately.
"""
import argparse
from datetime import timedelta, timezone
import json
import os
import subprocess
import sys
import time as wall

from . import prospective_capture_v19 as c
from . import prospective_capture_v22 as r

MODULE="backend.supreme.prospective_capture_v22"
KEYS=(r.DSN_KEY,"APCA_API_KEY_ID","APCA_API_SECRET_KEY")

def phases():
    from datetime import date
    result=[]
    for day in sorted(c.MANIFEST["sessions"]):
        for target in c.slots(date.fromisoformat(day)):
            for phase in ("entry","exit"):
                at=r.phase_target(target,phase)
                # Launch 100s early: within the frozen two-minute claim window.
                result.append((at-timedelta(seconds=100),target,phase))
    return sorted(result)

def schedule_report():
    return dict(manifest_sha256=r.SHA,phases=len(phases()),sessions=len(c.MANIFEST["sessions"]),
                first_utc=c.stamp(phases()[0][0]),last_utc=c.stamp(phases()[-1][0]),
                # No secret values, no actual market-data request.
                entries=[dict(launch_utc=c.stamp(a),slot_at=c.stamp(t),phase=p) for a,t,p in phases()],
                promotion_eligible=False)

def preflight():
    """Read-only DB plan/clock check. No quote calls during the locked holdout."""
    if not all(os.environ.get(k) for k in KEYS):
        return dict(ready=False,reason="missing_dedicated_dsn_or_market_data_credentials")
    try:
        with r.connect() as conn:
            r.Store(conn)
            db=conn.execute("SELECT to_regclass('supreme.prospective_v22_claims') IS NOT NULL, to_regclass('supreme.prospective_v22_events') IS NOT NULL").fetchone()
            if not all(db):return dict(ready=False,reason="v22_tables_missing")
    except Exception as e:
        return dict(ready=False,reason=type(e).__name__)
    return dict(ready=True,isolated_db_clock_and_plan_verified=True,
                latest_sip_entitlement_verified=False,actual_capture_started=False)

def run(clock=c.now,sleep=wall.sleep,launch=None):
    """Keep computer awake and terminal open. After downtime skip all expired
    phases; the V22 database claims prevent duplicate requests on restart.
    Individual children time out, no same-process retries.
    """
    if launch is None:
        def launch():
            # Inherit environment privately; never put secrets on command line.
            return subprocess.run([sys.executable,"-m",MODULE,"--scheduled"],
                                  timeout=240,check=False).returncode
    summary=dict(launched=0,expired=0,failed=0)
    for start,t,p in phases():
        while clock()<start:
            sleep(min(30,max(0,(start-clock()).total_seconds())))
        now=clock()
        if r.scheduled(now)!=(t,p):
            summary["expired"]+=1
            continue
        try:
            result=launch()
            summary["launched"]+=1
            if result:summary["failed"]+=1
        except (OSError,subprocess.TimeoutExpired):
            summary["launched"]+=1;summary["failed"]+=1
        print(json.dumps(dict(slot_at=c.stamp(t),phase=p,**summary)),flush=True)
    return summary

def main():
    p=argparse.ArgumentParser();p.add_argument("--plan",action="store_true");p.add_argument("--preflight",action="store_true");p.add_argument("--run",action="store_true")
    a=p.parse_args()
    if sum((a.plan,a.preflight,a.run))!=1:p.error("Choose one mode")
    if a.plan:print(json.dumps(schedule_report()));return
    if a.preflight:
        status=preflight();print(json.dumps(status));raise SystemExit(0 if status["ready"] else 1)
    if c.now()<c.contract.START:
        raise SystemExit("January pilot not open. Start on or after January 1, 2027.")
    if c.now()>r.phase_target(phases()[-1][1],"exit"):
        raise SystemExit("Pilot window ended. Use the frozen V22 audit.")
    status=preflight()
    if not status["ready"]:raise SystemExit("Read-only preflight failed: "+status["reason"])
    print(json.dumps(run()),flush=True)

if __name__=="__main__":main()
