"""Exact-key coverage audit of archived V6/V7 historical quote references."""
import json,sys
from pathlib import Path
from datetime import timedelta
from hashlib import sha256
from . import regime_replay_v6 as v6,market_replay_v7 as v7,quote_timing_v4 as qt
from .broad_training import SHA
from .spaced_training import digest
from .portfolio import time,number
from .model_v10 import START,END,NY,SYMBOLS

def audit(folder,result):
    p=Path(folder)
    raw=json.loads((p/'broad_cohort.json').read_text())
    if digest(raw)!=SHA:raise ValueError("Scanner cohort hash mismatch")
    cohort={str(r["decision_id"]):r for r in raw}
    refs={};conflicts=set();ids=set()
    for version,hashes,skip in ((6,v6.HASHES,3),(7,v7.HASHES,5)):
        for key,h in hashes.items():
            txt=(p/f'v{version}_compact_{key}.txt').read_text()
            if sha256(txt.encode()).hexdigest()!=h:raise ValueError("Quote compact hash mismatch")
            for line in txt.split(";"):
                fields=line.split(",");i=fields[0]
                if i in ids or len(fields[skip:])!=len(qt.OFFSETS):raise ValueError("Unexpected quote row")
                ids.add(i);r=cohort[i]
                t=time(r["decision_at"]).replace(second=0,microsecond=0)
                if not START<=t.astimezone(NY).date()<END:raise ValueError("Outside development")
                for o,q in zip(qt.OFFSETS,fields[skip:]):
                    k=r["symbol"],t+timedelta(minutes=o)
                    if q!="-":
                        bid,ask=map(number,q.split("/"))
                        if not 0<bid<=ask:raise ValueError("Invalid quote pair")
                    if k in refs and refs[k]!=q:conflicts.add(k)
                    refs[k]=q
    coverage={}
    for mode,rs in result["paths"].items():
        counts=dict(selected=len(rs),entry_valid=0,exit15_valid=0,exit30_valid=0,paired15=0,paired30=0)
        for row in rs:
            t,s=row[:2];t=time(t)
            if s not in SYMBOLS or not START<=t.astimezone(NY).date()<END:raise ValueError("Outside development")
            def valid(o):
                k=s,t+timedelta(minutes=o)
                return k not in conflicts and refs.get(k,"-")!="-"
            counts["entry_valid"]+=valid(1);counts["exit15_valid"]+=valid(16);counts["exit30_valid"]+=valid(31)
            counts["paired15"]+=valid(1) and valid(16);counts["paired30"]+=valid(1) and valid(31)
        coverage[mode]=counts
    return dict(source_scanner_ids=len(ids),quote_keys=len(refs),conflicts=len(conflicts),coverage=coverage,
                exact_symbol_and_asof_only=True,compact_quotes_not_fills=True)

if __name__=="__main__":
    print(json.dumps(audit(sys.argv[1],json.loads(Path(sys.argv[2]).read_text()))))
