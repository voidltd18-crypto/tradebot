"""Recover the frozen training cohort from original scanner exports.

Read-only source files, never contacts production or any broker. A mismatch
fails closed rather than changing the cohort or looking at newer outcomes.
"""
import argparse
import csv
import json
from datetime import timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from .portfolio import time, number
from .alpaca_history import SYMBOLS
from .market_features import START, END
from .spaced_training import SLOTS, validate_cohort

def reconstruct(paths, *, end=END):
    ny_zone=ZoneInfo("America/New_York")
    eligible=[]
    for path in sorted(paths):
        with Path(path).open(newline="",encoding="utf-8") as f:
            for record in csv.reader(f):
                if len(record)!=4 or record[1]!="v2_setup_decisions":
                    raise ValueError("Unexpected snapshot record")
                v=json.loads(record[3])
                if len(v)<11: raise ValueError("Invalid scanner row")
                t=time(v[1])
                if not START<=t<end: continue
                ny=t.astimezone(ny_zone)
                if v[2] not in SYMBOLS or v[3] not in ("APPROVED","REJECTED") or ny.weekday()>=5: continue
                m=ny.hour*60+ny.minute
                slot=next((i for i,s in enumerate(SLOTS) if s<=m<s+15),None)
                if slot is None or any(x is None for x in v[5:11]): continue
                if number(v[5])<=0 or not 0<=number(v[6])<=1 or number(v[10])<0: continue
                for x in v[7:10]: number(x)
                eligible.append((t,int(v[0]),v[2],v[3],ny.date(),slot))
    seen=set(); rows=[]
    for t,i,s,d,day,slot in sorted(eligible):
        k=(s,day,slot)
        if k in seen: continue
        seen.add(k)
        rows.append(dict(decision_id=str(i),decision_at=t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z"),
                         symbol=s,original_decision=d,slot=slot))
    return rows

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("snapshot_directory",type=Path)
    args=parser.parse_args()
    paths=list(args.snapshot_directory.glob("v2_setup_decisions-*.records.csv"))
    if not paths: raise SystemExit("No scanner export chunks")
    rows=reconstruct(paths)
    validate_cohort(rows)
    print(json.dumps(rows,allow_nan=False))

if __name__=="__main__": main()
