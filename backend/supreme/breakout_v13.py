"""Predeclared breakout-confirmation challenger. Offline development only."""
import json
from collections import defaultdict
from datetime import datetime,timedelta
from statistics import mean
from . import model_v10 as v10
from .portfolio import Candidate,number,time,simulate
from .spaced_training import digest

FIELDS=("t","symbol","prior_n","recent_n","prior_high","prior_close","recent_high","recent_close","prior_volume","recent_volume","entry","exit15","exit30")
MODES=("naive","confirmed","failed","gated")
COSTS=v10.COSTS

def grid(a=v10.START,b=v10.END):
    for t,s in v10.grid(a,b):
        yield t+timedelta(minutes=30),s

def sql(a,b):
    if not v10.START<=a<b<=v10.END or a.month!=(b-timedelta(days=1)).month:raise ValueError("Outside one development month")
    table,sha=("supreme.alpaca_bars_v1",v10.OCT_SHA) if a.month==10 else ("supreme.alpaca_bars_2026_jul_sep_v1",v10.EARLY_SHA)
    syms=",".join("('"+s+"')" for s in sorted(v10.SYMBOLS))
    p="b.bar_at BETWEEN g.t-interval '32 minutes' AND g.t-interval '8 minutes'"
    r="b.bar_at BETWEEN g.t-interval '7 minutes' AND g.t-interval '2 minutes'"
    fields=["g.t::text","g.s",f"count(b.bar_at) FILTER (WHERE {p})::int",f"count(b.bar_at) FILTER (WHERE {r})::int",
        f"max(b.high) FILTER (WHERE {p})::text",
        "max(b.close) FILTER (WHERE b.bar_at=g.t-interval '8 minutes')::text",
        f"max(b.high) FILTER (WHERE {r})::text",
        "max(b.close) FILTER (WHERE b.bar_at=g.t-interval '2 minutes')::text",
        f"sum(b.volume) FILTER (WHERE {p})::text",f"sum(b.volume) FILTER (WHERE {r})::text",
        *[f"max(b.open) FILTER (WHERE b.bar_at=g.t+interval '{i} minutes')::text" for i in (1,16,31)]]
    return f"""WITH grid AS (
 SELECT ((d::date+make_time(h,35,0)) AT TIME ZONE 'America/New_York') AS t,s
 FROM generate_series('{a}'::date,'{b-timedelta(days=1)}'::date,interval '1 day') d
 CROSS JOIN (VALUES (10),(11),(12),(13),(14)) hours(h)
 CROSS JOIN (VALUES {syms}) stocks(s) WHERE extract(isodow FROM d)<=5
 ), refs AS (
 SELECT g.t,g.s,jsonb_build_array({','.join(fields)}) AS r FROM grid g
 LEFT JOIN LATERAL (
 SELECT bar_at,open,high,close,volume FROM {table} b
 WHERE b.sha256='{sha}' AND b.symbol=g.s AND b.bar_at BETWEEN g.t-interval '32 minutes' AND g.t+interval '31 minutes'
 AND b.bar_at >= '{a}'::timestamptz AND b.bar_at < '{b}'::timestamptz OFFSET 0
 ) b ON true GROUP BY g.t,g.s)
 SELECT (t AT TIME ZONE 'America/New_York')::date::text AS day,jsonb_agg(r ORDER BY t,s) AS refs
 FROM refs GROUP BY 1 ORDER BY 1"""

def features(r):
    if r["prior_n"]!=25 or r["recent_n"]!=6:return None
    ph,pc,rh,rc,pv,rv=(number(r[k]) for k in FIELDS[4:10])
    if not 0<pc<=ph or not 0<rc<=rh or pv<=0 or rv<0:return None
    return dict(penetration=float(100*(rh/ph-1)),extension=float(100*(rc/ph-1)),
         momentum=float(100*(rc/pc-1)),volume_ratio=float(rv*25/(pv*6)))

def prepare(rows,expected=None):
    expected=set(grid()) if expected is None else set(expected);seen=set();groups=defaultdict(list)
    for arr in rows:
        if len(arr)!=len(FIELDS):raise ValueError("Wrong evidence shape")
        r=dict(zip(FIELDS,arr));t=time(r["t"]);key=t,r["symbol"]
        if key not in expected or key in seen:raise ValueError("Unexpected or duplicate grid row")
        seen.add(key)
        for k in ("entry","exit15","exit30"):
            if r[k] is not None and number(r[k])<=0:raise ValueError("Invalid reference")
        f=features(r)
        if f is not None:groups[t].append(r|f)
    if seen!=expected:raise ValueError("Incomplete grid")
    result=[]
    for t,rs in sorted(groups.items()):
        if len(rs)<8:continue
        breadth=sum(r["momentum"]>0 for r in rs)/len(rs)
        for r in rs:
            r["t"]=t.isoformat();r["breadth"]=breadth
            r["breakout"]=r["penetration"]>=.05
            r["confirmed"]=r["breakout"] and .05<=r["extension"]<=.5 and r["volume_ratio"]>=1.5 and breadth>=.5
            r["failed"]=r["breakout"] and r["extension"]<0
            r["entry_at"]=(t+timedelta(minutes=1)).isoformat()
            for n in (15,30):
                r[f"exit_at{n}"]=(t+timedelta(minutes=n+1)).isoformat()
                e,z=r["entry"],r[f"exit{n}"]
                r[f"y{n}"]=float(100*(number(z)/number(e)-1)) if e is not None and z is not None else None
            result.append(r)
    return result

def choose(rows):
    groups=defaultdict(list)
    for r in rows:groups[r["t"]].append(r)
    paths={k:[] for k in MODES[:-1]}
    for _,rs in sorted(groups.items()):
        for k,eligible in (("naive",[r for r in rs if r["breakout"]]),
                            ("confirmed",[r for r in rs if r["confirmed"]]),
                            ("failed",[r for r in rs if r["failed"]])):
            if eligible:paths[k].append(min(eligible,key=lambda r:(-r["penetration"],r["symbol"])))
    return paths

def metrics(rows,n):
    # Use same metric definitions and missing-reference protections as V10.
    m=v10.metrics([dict(r,y=r[f"y{n}"]) for r in rows])
    m["wins"]={str(c):sum(r[f"y{n}"] is not None and r[f"y{n}"]>c for r in rows) for c in COSTS}
    return m

def summarize(paths):
    return {k:{str(n):metrics(v,n) for n in (15,30)} for k,v in paths.items()}

def evaluate(raw):
    rows=prepare(raw);folds=[];outer={k:[] for k in MODES}
    prior_ok=False
    for a,b in zip(v10.FOLDS,v10.FOLDS[1:]):
        cutoff=datetime(a.year,a.month,a.day,tzinfo=v10.NY)
        test=[r for r in rows if a<=time(r["t"]).astimezone(v10.NY).date()<b]
        paths=choose(test);paths["gated"]=paths["confirmed"] if prior_ok else []
        m=summarize(paths)
        folds.append(dict(month=str(a),prior_gate=prior_ok,eligible=len(test),metrics=m))
        # Next month's gate uses only settled earlier evidence; no threshold search.
        next_cutoff=datetime(b.year,b.month,b.day,tzinfo=v10.NY)
        prior_ok=all(time(r["exit_at30"])<next_cutoff for r in paths["confirmed"]) and v10.qualify(m["confirmed"]["30"])
        if a.month>=9:
            for k,v in paths.items():outer[k]+=v
    agg=summarize(outer);portfolios={}
    for k,rs in outer.items():
        cs=[Candidate(r["t"]+r["symbol"],r["symbol"],time(r["entry_at"]),time(r["exit_at30"]) if r["y30"] is not None else None,
                     number(r["y30"]) if r["y30"] is not None else None) for r in rs if r["entry"] is not None]
        portfolios[k]={str(c):simulate(cs,time("2026-11-01T00:00:00Z"),cost_pct=str(c)) for c in COSTS}
    m=agg["gated"]["30"];blocks=["bar_reference_not_executable","development_dates_reused"]
    if m["entered"]<50:blocks.append("insufficient_admissions")
    if m["days"]<15:blocks.append("insufficient_dates")
    if m["max_share"]>.4:blocks.append("concentration")
    if m["missing_entry"] or m["unresolved"]:blocks.append("unresolved")
    if any(f["metrics"]["gated"]["30"]["entered"]==0 for f in folds[1:]):blocks.append("inactive_fold")
    for c,ret in m["net"].items():
        if ret is None or ret<=0:blocks.append("nonpositive_"+c)
    # Same-time paired comparisons when both types exist; different stocks possible.
    paired={}
    for k in ("naive","failed"):
        reg={r["t"]:r for r in outer[k]}
        pairs=[(r,reg[r["t"]]) for r in outer["confirmed"] if r["t"] in reg and r["y30"] is not None and reg[r["t"]]["y30"] is not None]
        paired[k]=dict(n=len(pairs),different_symbol=sum(a["symbol"]!=b["symbol"] for a,b in pairs),
                       mean_delta=mean(a["y30"]-b["y30"] for a,b in pairs) if pairs else None)
    # Counts over all events, not only highest penetration.
    events={}
    for k in ("breakout","confirmed","failed"):
        event=[r for r in rows if time(r["t"]).astimezone(v10.NY).month>=9 and r[k]]
        events[k]={str(n):metrics(event,n) for n in (15,30)}
    path_fields=("t","symbol","penetration","extension","momentum","volume_ratio","breadth","entry","exit15","exit30","y15","y30")
    return dict(evidence_sha256=digest(raw),grid_rows=len(raw),eligible=len(rows),folds=folds,outer=agg,
        all_events=events,paired=paired,portfolio=portfolios,path_fields=path_fields,
        paths={k:[[r[f] for f in path_fields] for r in rs] for k,rs in outer.items()},
        gate=dict(blocks=blocks,development_gate_pass=False,promotion_eligible=False),
        holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)

if __name__=="__main__":
    import sys
    from pathlib import Path
    print(json.dumps(evaluate(json.loads(Path(sys.argv[1]).read_text())),allow_nan=False))
