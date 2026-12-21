"""Fixed-clock, causal cross-sectional development research; no orders or network."""
from collections import defaultdict, Counter
from datetime import date, datetime, timedelta
from statistics import mean, median
from zoneinfo import ZoneInfo
from .alpaca_history import SYMBOLS
from .portfolio import Candidate, simulate, time, number
from .spaced_training import digest

NY=ZoneInfo("America/New_York")
START=date(2026,10,1)
END=date(2026,11,1)
BAR_SHA="53572cbd02c42029839dd0ea31db76fad90b3eedf2c4d980c34bba9ca221d9a6"
SLOTS=(10,11,12,13,14)
COSTS=(.2,.5)
POLICIES=("relative_volume","momentum_only","equal_universe")
FOLDS=((date(2026,10,1),date(2026,10,9)),(date(2026,10,9),date(2026,10,22)),(date(2026,10,22),END))

def grid(start=START,end=END):
    if not START<=start<end<=END:raise ValueError("Outside October development")
    d=start
    while d<end:
        if d.weekday()<5:
            for h in SLOTS:
                t=datetime(d.year,d.month,d.day,h,5,tzinfo=NY)
                for s in sorted(SYMBOLS):yield t,s
        d+=timedelta(days=1)

def sql(start=START,end=END):
    """Only bounded exact historical timestamp joins; complete grid retained."""
    vals=",".join("('%s'::timestamptz,'%s')"%(t.isoformat(),s) for t,s in grid(start,end))
    return f"""WITH grid(t,s) AS (VALUES {vals})
SELECT g.t::text AS decision_at,g.s AS symbol,
 count(b.bar_at) FILTER (WHERE b.bar_at BETWEEN g.t-interval '16 minutes' AND g.t-interval '2 minutes')::int AS recent_n,
 count(b.bar_at) FILTER (WHERE b.bar_at BETWEEN g.t-interval '31 minutes' AND g.t-interval '17 minutes')::int AS prior_n,
 max(b.close) FILTER (WHERE b.bar_at=g.t-interval '16 minutes')::text AS old_close,
 max(b.close) FILTER (WHERE b.bar_at=g.t-interval '2 minutes')::text AS recent_close,
 sum(b.volume) FILTER (WHERE b.bar_at BETWEEN g.t-interval '16 minutes' AND g.t-interval '2 minutes')::text AS recent_volume,
 sum(b.volume) FILTER (WHERE b.bar_at BETWEEN g.t-interval '31 minutes' AND g.t-interval '17 minutes')::text AS prior_volume,
 avg(b.volume*b.close) FILTER (WHERE b.bar_at BETWEEN g.t-interval '16 minutes' AND g.t-interval '2 minutes')::text AS dollar_volume,
 max(b.open) FILTER (WHERE b.bar_at=g.t+interval '1 minute')::text AS entry_open,
 max(b.open) FILTER (WHERE b.bar_at=g.t+interval '61 minutes')::text AS exit_open
FROM grid g LEFT JOIN supreme.alpaca_bars_v1 b ON b.sha256='{BAR_SHA}' AND b.symbol=g.s
 AND b.bar_at>='2026-10-01'::timestamptz AND b.bar_at<'2026-11-01'::timestamptz
 AND (b.bar_at BETWEEN g.t-interval '31 minutes' AND g.t-interval '2 minutes'
 OR b.bar_at IN (g.t+interval '1 minute',g.t+interval '61 minutes'))
GROUP BY g.t,g.s ORDER BY g.t,g.s"""

def features(r):
    if r["recent_n"]!=15 or r["prior_n"]!=15:return None
    old,now,vol,prev,dollar=(number(r[k]) for k in ("old_close","recent_close","recent_volume","prior_volume","dollar_volume"))
    if min(old,now,prev)<=0 or min(vol,dollar)<0:return None
    return dict(momentum=float(100*(now/old-1)),volume_ratio=float(vol/prev),dollar_volume=float(dollar))

def select(rows,policy):
    """No reference prices after decision read here; no tuning or fitting."""
    if policy not in POLICIES:raise ValueError("Invalid policy")
    valid=[(r,features(r)) for r in rows]
    valid=[(r,f) for r,f in valid if f is not None]
    if len(valid)<8:return []
    if policy=="equal_universe":return [r["symbol"] for r,f in valid]
    if policy=="momentum_only":
        return [min(valid,key=lambda p:(-p[1]["momentum"],p[0]["symbol"]))[0]["symbol"]]
    breadth=sum(f["momentum"]>0 for r,f in valid)/len(valid)
    if breadth<.5:return []
    qualified=[]
    for r,f in valid:
        peer=median(g["momentum"] for other,g in valid if other["symbol"]!=r["symbol"])
        relative=f["momentum"]-peer
        if f["momentum"]>=.2 and relative>=.15 and f["volume_ratio"]>=1.5 and f["dollar_volume"]>=100000:
            qualified.append((relative,r["symbol"]))
    return [min(qualified,key=lambda p:(-p[0],p[1]))[1]] if qualified else []

def evaluate(rows):
    expected={(t,s) for t,s in grid()}
    groups=defaultdict(list);seen=set()
    for r in rows:
        t=time(r["decision_at"]);k=t,r["symbol"]
        if k not in expected or k in seen:raise ValueError("Unexpected or duplicate grid reference")
        seen.add(k);groups[t].append(r)
        for field in ("entry_open","exit_open"):
            if r[field] is not None and number(r[field])<=0:raise ValueError("Invalid price")
    if seen!=expected:raise ValueError("Incomplete grid")
    paths={p:[] for p in POLICIES}
    for t,group in sorted(groups.items()):
        for p in POLICIES:
            selected=select(group,p)
            for r in sorted(group,key=lambda r:r["symbol"]):
                if r["symbol"] not in selected:continue
                entry=r["entry_open"];exit=r["exit_open"]
                gross=float(100*(number(exit)/number(entry)-1)) if entry is not None and exit is not None else None
                paths[p].append(dict(symbol=r["symbol"],decision_at=t.isoformat(),entry_at=(t+timedelta(minutes=1)).isoformat(),
                        exit_at=(t+timedelta(minutes=61)).isoformat(),entry_open=entry,exit_open=exit,gross_return_pct=gross,
                        status="missing_entry" if entry is None else "missing_exit" if exit is None else "resolved"))
    def summarize(ps):
        entered=[r for r in ps if r["status"]!="missing_entry"]
        resolved=[r for r in entered if r["status"]=="resolved"];v=[r["gross_return_pct"] for r in resolved]
        counts=Counter(r["symbol"] for r in entered)
        return dict(selected=len(ps),entered=len(entered),resolved=len(v),missing_entry=len(ps)-len(entered),
            unresolved=len(entered)-len(v),days=len({r["decision_at"][:10] for r in entered}),
            max_symbol_share=max(counts.values(),default=0)/len(entered) if entered else 0,
            gross_mean_pct=mean(v) if v else None,net_mean_pct={str(c):mean(x-c for x in v) if v else None for c in COSTS})
    # First block is reported, never used to tune; later blocks are forward development.
    metrics={p:summarize(ps) for p,ps in paths.items()}
    folds=[dict(start=str(a),end=str(b),metrics={p:summarize([r for r in ps if a<=date.fromisoformat(r["decision_at"][:10])<b]) for p,ps in paths.items()}) for a,b in FOLDS]
    forward={p:[r for r in ps if date.fromisoformat(r["decision_at"][:10])>=FOLDS[1][0]] for p,ps in paths.items()}
    fm={p:summarize(ps) for p,ps in forward.items()}
    book={}
    for p,ps in forward.items():
        candidates=[Candidate(r["decision_at"]+r["symbol"],r["symbol"],time(r["entry_at"]),time(r["exit_at"]) if r["status"]=="resolved" else None,
            number(r["gross_return_pct"]) if r["status"]=="resolved" else None) for r in ps if r["status"]!="missing_entry"]
        book[p]={str(c):simulate(candidates,time("2026-11-01T00:00:00Z"),cost_pct=str(c)) for c in COSTS}
    m=fm["relative_volume"];blocks=["earlier_full_session_data_missing","bar_reference_not_executable"]
    if m["entered"]<50:blocks.append("insufficient_admissions")
    if m["days"]<15:blocks.append("insufficient_dates")
    if any(not f["metrics"]["relative_volume"]["entered"] for f in folds[1:]):blocks.append("inactive_fold")
    if m["max_symbol_share"]>.4:blocks.append("concentration")
    if m["unresolved"] or m["missing_entry"]:blocks.append("unresolved_reference")
    for c,n in m["net_mean_pct"].items():
        if n is None or n<=0:blocks.append("nonpositive_"+c)
    return dict(grid_rows=len(rows),grid_slots=len(groups),complete_feature_rows=sum(features(r) is not None for r in rows),
        complete_slots=sum(sum(features(r) is not None for r in rs)>=8 for rs in groups.values()),evidence_sha256=digest(rows),
        overall=metrics,folds=folds,forward=fm,portfolio=book,paths=paths,gate=dict(blocks=blocks,development_gate_pass=False,promotion_eligible=False),
        holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    rows=json.loads(Path(sys.argv[1]).read_text())
    print(json.dumps(evaluate(rows),allow_nan=False))
