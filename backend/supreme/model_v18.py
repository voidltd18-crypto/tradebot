"""Frozen V10 replication on April–June. Benchmarks are causal context, not labels.
No actual fills, no executable quote claims, no holdout access.
"""
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median
from . import model_v10 as base
from .portfolio import Candidate, simulate, time, number
from .spaced_training import digest

START, END = date(2026,4,1), date(2026,7,1)
FOLDS = (date(2026,5,1),date(2026,6,1),END)
TABLE = "supreme.alpaca_bars_2026_apr_jun_v18"
BENCHMARKS = ("SPY","QQQ")
SYMBOLS = tuple(sorted(base.SYMBOLS))
ALL = SYMBOLS+BENCHMARKS

def grid(a=START,b=END):
    if not START<=a<b<=END: raise ValueError("Development dates only")
    while a<b:
        if a.weekday()<5:
            for h in base.SLOTS:
                for s in ALL: yield datetime(a.year,a.month,a.day,h,5,tzinfo=base.NY),s
        a+=timedelta(days=1)

def sql(a,b,sha):
    if not START<=a<b<=END or a.month!=(b-timedelta(days=1)).month or not re.fullmatch("[a-f0-9]{64}",sha):
        raise ValueError("Invalid development query")
    # Reuse exact V10 SQL window; replace only closed constants and table.
    old_a=date(2026,a.month+3,a.day)
    old_b=date(2026,b.month+3,b.day)
    q=base.sql(old_a,old_b)
    q=q.replace(base.EARLY_SHA,sha).replace("supreme.alpaca_bars_2026_jul_sep_v1",TABLE)
    q=q.replace("VALUES "+",".join("('"+s+"')" for s in sorted(base.SYMBOLS)),
                "VALUES "+",".join("('"+s+"')" for s in ALL))
    # End-minus-one and timestamp filter must be translated independently.
    for old,new in ((old_a,a),(old_b-timedelta(days=1),b-timedelta(days=1)),(old_b,b)):
        q=q.replace(str(old),str(new))
    return q

def prepare(rows):
    expected=set(grid());seen=set();groups=defaultdict(list)
    for values in rows:
        if len(values)!=len(base.FIELDS):raise ValueError("Wrong reference shape")
        r=dict(zip(base.FIELDS,values));t=time(r["decision_at"]);key=(t,r["symbol"])
        if key not in expected or key in seen:raise ValueError("Unexpected or duplicate grid row")
        seen.add(key);groups[t].append(r)
        for k in ("entry_open","exit_open"):
            if r[k] is not None and number(r[k])<=0:raise ValueError("Invalid price")
    if seen!=expected:raise ValueError("Incomplete grid")
    out=[]
    for t,rs in sorted(groups.items()):
        valid=[(r,base.raw(r)) for r in rs]
        bench={r["symbol"]:x[0] for r,x in valid if x is not None and r["symbol"] in BENCHMARKS}
        stocks=[(r,x) for r,x in valid if x is not None and r["symbol"] in SYMBOLS]
        if len(stocks)<8:continue
        breadth=sum(x[0]>0 for _,x in stocks)/len(stocks)
        for r,x in stocks:
            peer=median(v[0] for other,v in stocks if other["symbol"]!=r["symbol"])
            e,z=r["entry_open"],r["exit_open"]
            y=float(100*(number(z)/number(e)-1)) if e is not None and z is not None else None
            out.append(dict(t=t.isoformat(),symbol=r["symbol"],x=x+[x[0]-peer,breadth,peer,x[0]*breadth,x[0]*x[5]],
                            y=y,entry=e,exit=z,entry_at=(t+timedelta(minutes=1)).isoformat(),exit_at=(t+timedelta(minutes=61)).isoformat(),
                            both_benchmarks_up=len(bench)==2 and all(v>0 for v in bench.values()),benchmark_complete=len(bench)==2))
    return out

def evaluate(rows):
    prepared=prepare(rows);folds=[];prior_ok=False;outer=defaultdict(list)
    for a,b in zip(FOLDS,FOLDS[1:]):
        cutoff=datetime(a.year,a.month,a.day,tzinfo=base.NY)
        m=base.fit(prepared,cutoff)
        test=[r for r in prepared if a<=time(r["t"]).astimezone(base.NY).date()<b]
        p=base.choose(test,m)
        p["benchmark_stress"]=[r for r in p["stress"] if r["both_benchmarks_up"]]
        p["gated"]=p["stress"] if prior_ok else []
        summaries={k:base.metrics(v) for k,v in p.items()}
        folds.append(dict(start=str(a),end_exclusive=str(b),model=m,available=len(test),prior_gate=prior_ok,
                          benchmark_complete=sum(r["benchmark_complete"] for r in test),metrics=summaries))
        prior_ok=base.qualify(summaries["stress"])
        for k,v in p.items():outer[k]+=v
    agg={k:base.metrics(v) for k,v in outer.items()}
    portfolios={}
    for k,rs in outer.items():
        cs=[Candidate(r["t"]+r["symbol"],r["symbol"],time(r["entry_at"]),time(r["exit_at"]) if r["y"] is not None else None,
                      number(r["y"]) if r["y"] is not None else None) for r in rs if r["entry"] is not None]
        portfolios[k]={str(c):simulate(cs,time("2026-07-01T00:00:00Z"),cost_pct=str(c)) for c in base.COSTS}
    blocks=["bar_reference_not_executable","retrospective_universe_selection"]
    if not all(base.qualify(f["metrics"]["stress"]) for f in folds):blocks.append("stress_fold_failed")
    if not base.qualify(agg["gated"]):blocks.append("gated_path_failed")
    if agg["gated"]["entered"]<50 or agg["gated"]["days"]<15:blocks.append("insufficient_independent_admissions")
    return dict(grid_rows=len(rows),eligible=len(prepared),evidence_sha256=digest(rows),folds=folds,aggregate=agg,portfolio=portfolios,
                feature_names=base.NAMES,blocks=blocks,development_gate_pass=False,actual_fills=False,actual_costs=False,
                promotion_eligible=False,holdout_accessed=False)

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    print(json.dumps(evaluate(json.loads(Path(sys.argv[1]).read_text())),allow_nan=False))
