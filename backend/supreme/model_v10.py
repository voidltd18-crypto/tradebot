"""Frozen, offline walk-forward ridge challenger on the July–October bar archive."""
import json, math
from collections import defaultdict, Counter
from datetime import date, datetime, timedelta
from statistics import mean, median, pstdev
from zoneinfo import ZoneInfo
from .alpaca_history import SYMBOLS
from .portfolio import Candidate, simulate, time, number
from .spaced_training import digest

START=date(2026,7,1); END=date(2026,11,1)
NY=ZoneInfo("America/New_York")
EARLY_SHA="79ac9618e2fb1403f74811bfc172b6e3ab37317be72306b3676260e5ecb32dbf"
OCT_SHA="53572cbd02c42029839dd0ea31db76fad90b3eedf2c4d980c34bba9ca221d9a6"
NAMES=("momentum14","momentum5","prior14","range","position","log_relative_volume","log_dollar_volume","peer_relative","breadth","peer_momentum","momentum_x_breadth","momentum_x_volume")
FOLDS=(date(2026,8,1),date(2026,9,1),date(2026,10,1),END)
COSTS=(.2,.5)
SLOTS=(10,11,12,13,14)
FIELDS=("decision_at","symbol","recent_n","prior_n","c2","c7","c16","c17","c31","hi","lo","recent_volume","prior_volume","dollar_volume","entry_open","exit_open")

def grid(a=START,b=END):
    if not START<=a<b<=END:raise ValueError("Outside development")
    while a<b:
        if a.weekday()<5:
            for h in SLOTS:
                for s in sorted(SYMBOLS):yield datetime(a.year,a.month,a.day,h,5,tzinfo=NY),s
        a+=timedelta(days=1)

def sql(a,b):
    if not START<=a<b<=END or a.month!= (b-timedelta(days=1)).month:raise ValueError("One development month per query")
    table,sha=("supreme.alpaca_bars_v1",OCT_SHA) if a.month==10 else ("supreme.alpaca_bars_2026_jul_sep_v1",EARLY_SHA)
    # Date literals and symbols from closed research universe; exact timestamp reference queries.
    syms=",".join("('"+s+"')" for s in sorted(SYMBOLS))
    fields=",".join([
        "g.t::text","g.s","count(b.bar_at) FILTER (WHERE b.bar_at BETWEEN g.t-interval '16 minutes' AND g.t-interval '2 minutes')::int",
        "count(b.bar_at) FILTER (WHERE b.bar_at BETWEEN g.t-interval '31 minutes' AND g.t-interval '17 minutes')::int",
        *[f"max(b.close) FILTER (WHERE b.bar_at=g.t-interval '{i} minutes')::text" for i in (2,7,16,17,31)],
        "max(b.high) FILTER (WHERE b.bar_at BETWEEN g.t-interval '16 minutes' AND g.t-interval '2 minutes')::text",
        "min(b.low) FILTER (WHERE b.bar_at BETWEEN g.t-interval '16 minutes' AND g.t-interval '2 minutes')::text",
        "sum(b.volume) FILTER (WHERE b.bar_at BETWEEN g.t-interval '16 minutes' AND g.t-interval '2 minutes')::text",
        "sum(b.volume) FILTER (WHERE b.bar_at BETWEEN g.t-interval '31 minutes' AND g.t-interval '17 minutes')::text",
        "avg(b.volume*b.close) FILTER (WHERE b.bar_at BETWEEN g.t-interval '16 minutes' AND g.t-interval '2 minutes')::text",
        "max(b.open) FILTER (WHERE b.bar_at=g.t+interval '1 minute')::text",
        "max(b.open) FILTER (WHERE b.bar_at=g.t+interval '61 minutes')::text"])
    return f"""WITH grid AS (
 SELECT ((d::date + make_time(h,5,0)) AT TIME ZONE 'America/New_York') AS t,s
 FROM generate_series('{a}'::date, '{b-timedelta(days=1)}'::date, interval '1 day') d
 CROSS JOIN (VALUES (10),(11),(12),(13),(14)) hours(h)
 CROSS JOIN (VALUES {syms}) stocks(s) WHERE extract(isodow FROM d) <= 5
 ), refs AS (
 SELECT g.t,g.s,jsonb_build_array({fields}) AS r FROM grid g
 LEFT JOIN LATERAL (
 SELECT bar_at,open,high,low,close,volume FROM {table} b
 WHERE b.sha256='{sha}' AND b.symbol=g.s
 AND b.bar_at BETWEEN g.t-interval '31 minutes' AND g.t+interval '61 minutes'
 AND b.bar_at >= '{a}'::timestamptz AND b.bar_at < '{b}'::timestamptz OFFSET 0
 ) b ON true
 GROUP BY g.t,g.s)
 SELECT (t AT TIME ZONE 'America/New_York')::date::text AS day,jsonb_agg(r ORDER BY t,s) AS refs
 FROM refs GROUP BY 1 ORDER BY 1"""

def raw(r):
    if r["recent_n"]!=15 or r["prior_n"]!=15:return None
    c2,c7,c16,c17,c31,hi,lo,v,p,d=(float(number(r[k])) for k in FIELDS[4:14])
    if not 0<lo<=min(c2,c7,c16)<=max(c2,c7,c16)<=hi or min(c17,c31,p)<=0 or min(v,d)<0:return None
    return [100*(c2/c16-1),100*(c2/c7-1),100*(c17/c31-1),100*(hi/lo-1),
            2*(c2-lo)/(hi-lo)-1 if hi>lo else 0.,math.log1p(v/p),math.log1p(d)]

def prepare(rows):
    expected=set(grid());seen=set();groups=defaultdict(list)
    for values in rows:
        if len(values)!=len(FIELDS):raise ValueError("Wrong evidence shape")
        r=dict(zip(FIELDS,values));t=time(r["decision_at"]);k=t,r["symbol"]
        if k not in expected or k in seen:raise ValueError("Unexpected or duplicate grid row")
        seen.add(k);groups[t].append(r)
        for f in ("entry_open","exit_open"):
            if r[f] is not None and number(r[f])<=0:raise ValueError("Invalid reference")
    if seen!=expected:raise ValueError("Incomplete evidence")
    out=[]
    for t,rs in sorted(groups.items()):
        valid=[(r,raw(r)) for r in rs];valid=[(r,x) for r,x in valid if x is not None]
        if len(valid)<8:continue
        breadth=sum(x[0]>0 for _,x in valid)/len(valid)
        for r,x in valid:
            peer=median(v[0] for other,v in valid if other["symbol"]!=r["symbol"])
            features=x+[x[0]-peer,breadth,peer,x[0]*breadth,x[0]*x[5]]
            e,z=r["entry_open"],r["exit_open"]
            y=float(100*(number(z)/number(e)-1)) if e is not None and z is not None else None
            out.append(dict(t=t.isoformat(),symbol=r["symbol"],x=features,y=y,
                 entry=e,exit=z,entry_at=(t+timedelta(minutes=1)).isoformat(),exit_at=(t+timedelta(minutes=61)).isoformat()))
    return out

def fit(rows,cutoff):
    # Fit only fully resolved outcomes strictly before the next test month.
    train=[r for r in rows if time(r["exit_at"])<cutoff and r["y"] is not None]
    if len(train)<200:raise ValueError("Insufficient prior evidence")
    n=len(NAMES);columns=list(zip(*(r["x"] for r in train)))
    mu=[mean(c) for c in columns];sd=[max(pstdev(c),1e-8) for c in columns]
    def vec(r):return [1.]+[max(-5.,min(5.,(v-m)/s)) for v,m,s in zip(r["x"],mu,sd)]
    X=[vec(r) for r in train];Y=[max(-10.,min(10.,r["y"])) for r in train];reg=.1*len(train)
    a=[[sum(x[i]*x[j] for x in X)+(reg if i==j and i else 0.) for j in range(n+1)] for i in range(n+1)]
    b=[sum(x[i]*y for x,y in zip(X,Y)) for i in range(n+1)]
    for i in range(n+1):
        k=max(range(i,n+1),key=lambda k:abs(a[k][i]));a[i],a[k]=a[k],a[i];b[i],b[k]=b[k],b[i]
        p=a[i][i]
        if abs(p)<1e-12:raise ValueError("Singular system")
        a[i]=[v/p for v in a[i]];b[i]/=p
        for k in range(n+1):
            if k==i:continue
            f=a[k][i];a[k]=[v-f*w for v,w in zip(a[k],a[i])];b[k]-=f*b[i]
    if not all(math.isfinite(v) for v in b):raise ValueError("Nonfinite model")
    return dict(mean=mu,sd=sd,coeff=b,n=len(train),last_exit=max(r["exit_at"] for r in train))

def score(r,m):
    return sum(v*w for v,w in zip([1.]+[max(-5.,min(5.,(v-u)/s)) for v,u,s in zip(r["x"],m["mean"],m["sd"])],m["coeff"]))

def metrics(rs):
    entered=[r for r in rs if r["entry"] is not None];resolved=[r for r in entered if r["y"] is not None]
    v=[r["y"] for r in resolved];cnt=Counter(r["symbol"] for r in entered)
    return dict(selected=len(rs),entered=len(entered),resolved=len(v),missing_entry=len(rs)-len(entered),unresolved=len(entered)-len(v),
        days=len({r["t"][:10] for r in entered}),max_share=max(cnt.values(),default=0)/len(entered) if entered else 0.,
        gross_mean=mean(v) if v else None,net={str(c):mean(x-c for x in v) if v else None for c in COSTS})

def qualify(m):
    return m["entered"]>=15 and m["days"]>=5 and m["max_share"]<=.4 and not m["missing_entry"] and not m["unresolved"] and m["net"]["0.5"] is not None and m["net"]["0.5"]>0

def choose(rows,model):
    groups=defaultdict(list)
    for r in rows:groups[r["t"]].append(dict(r,score=score(r,model)))
    paths={k:[] for k in ("top1","stress","momentum","v9","all")}
    for t,rs in sorted(groups.items()):
        ranked=min(rs,key=lambda r:(-r["score"],r["symbol"]))
        paths["top1"].append(ranked)
        if ranked["score"]>.5:paths["stress"].append(ranked)
        paths["momentum"].append(min(rs,key=lambda r:(-r["x"][0],r["symbol"])))
        v9=[r for r in rs if r["x"][8]>=.5 and r["x"][0]>=.2 and r["x"][7]>=.15 and r["x"][5]>=math.log1p(1.5) and r["x"][6]>=math.log1p(100000)]
        if v9:paths["v9"].append(min(v9,key=lambda r:(-r["x"][7],r["symbol"])))
        paths["all"]+=rs
    return paths

def evaluate(rows):
    prepared=prepare(rows);folds=[];outer=defaultdict(list);prior_ok=False
    for a,b in zip(FOLDS,FOLDS[1:]):
        cutoff=datetime(a.year,a.month,a.day,tzinfo=NY)
        m=fit(prepared,cutoff);test=[r for r in prepared if a<=time(r["t"]).astimezone(NY).date()<b]
        p=choose(test,m)
        p["gated"]=p["stress"] if prior_ok else []
        summarize={k:metrics(v) for k,v in p.items()}
        folds.append(dict(start=str(a),end=str(b),model=m,available=len(test),prior_gate=prior_ok,metrics=summarize))
        prior_ok=qualify(summarize["stress"])
        if a.month>=9:
            for k,v in p.items():outer[k]+=v
    agg={k:metrics(v) for k,v in outer.items()};m=agg["gated"];blocks=["bar_reference_not_executable"]
    if m["entered"]<50:blocks.append("insufficient_admissions")
    if m["days"]<15:blocks.append("insufficient_dates")
    if m["max_share"]>.4:blocks.append("concentration")
    if m["missing_entry"] or m["unresolved"]:blocks.append("unresolved")
    if any(f["metrics"]["gated"]["entered"]==0 for f in folds[1:]):blocks.append("inactive_fold")
    for c,n in m["net"].items():
        if n is None or n<=0:blocks.append("nonpositive_"+c)
    portfolios={}
    for k,rs in outer.items():
        cs=[Candidate(r["t"]+r["symbol"],r["symbol"],time(r["entry_at"]),time(r["exit_at"]) if r["y"] is not None else None,
                   number(r["y"]) if r["y"] is not None else None) for r in rs if r["entry"] is not None]
        portfolios[k]={str(c):simulate(cs,time("2026-11-01T00:00:00Z"),cost_pct=str(c)) for c in COSTS}
    # Compact selected paths; all predictions reconstructible from exact raw source and models.
    paths={k:[[r["t"],r["symbol"],r["score"],r["entry"],r["exit"],r["y"]] for r in rs] for k,rs in outer.items() if k!="all"}
    return dict(grid_rows=len(rows),eligible=len(prepared),evidence_sha256=digest(rows),feature_names=NAMES,folds=folds,
        outer=agg,portfolio=portfolios,paths=paths,gate=dict(blocks=blocks,development_gate_pass=False,promotion_eligible=False),
        holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)

if __name__=="__main__":
    import sys
    from pathlib import Path
    print(json.dumps(evaluate(json.loads(Path(sys.argv[1]).read_text())),allow_nan=False))
