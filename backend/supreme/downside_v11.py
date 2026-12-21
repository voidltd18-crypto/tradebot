"""Research-only adverse-excursion challenger; no broker or holdout access."""
import json, math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from statistics import mean, pstdev
from . import model_v10 as v10
from .portfolio import Candidate, simulate, time, number
from .spaced_training import digest

V10_HASH="56b9c22efcac9d747f480c6d00608e11c7ecc04020b7049aeb6b94d70f68a283"
FEATURES=v10.NAMES+("pre30_range","pre30_distance_high","pre30_down_fraction")
FIELDS=("decision_at","symbol","pre_n","pre_hi","pre_lo","pre_down","future_n","future_low","future_high")
# All thresholds predeclared. Adverse excursion means >=1% fall from entry
# reference, not actual stop execution. No tuning on September or October.
TAIL=-1.0
RISK_CEILING=.25
RISK_PENALTY=1.0
COSTS=v10.COSTS

def sql(a,b):
    if not v10.START<=a<b<=v10.END or a.month!=(b-timedelta(days=1)).month:raise ValueError("Outside one development month")
    table,sha=("supreme.alpaca_bars_v1",v10.OCT_SHA) if a.month==10 else ("supreme.alpaca_bars_2026_jul_sep_v1",v10.EARLY_SHA)
    syms=",".join("('"+s+"')" for s in sorted(v10.SYMBOLS))
    return f"""WITH grid AS (
 SELECT ((d::date+make_time(h,5,0)) AT TIME ZONE 'America/New_York') AS t,s
 FROM generate_series('{a}'::date,'{b-timedelta(days=1)}'::date,interval '1 day') d
 CROSS JOIN (VALUES (10),(11),(12),(13),(14)) hours(h)
 CROSS JOIN (VALUES {syms}) stocks(s) WHERE extract(isodow FROM d)<=5
 ), refs AS (
 SELECT g.t,g.s,jsonb_build_array(g.t::text,g.s,p.n,p.hi,p.lo,p.down,f.n,f.lo,f.hi) AS r
 FROM grid g
 CROSS JOIN LATERAL (SELECT count(*)::int AS n,max(high)::text AS hi,min(low)::text AS lo,
 count(*) FILTER (WHERE close<open)::int AS down FROM {table} b
 WHERE b.sha256='{sha}' AND b.symbol=g.s AND b.bar_at BETWEEN g.t-interval '31 minutes' AND g.t-interval '2 minutes'
 AND b.bar_at>='{a}'::timestamptz AND b.bar_at<'{b}'::timestamptz) p
 CROSS JOIN LATERAL (SELECT count(*)::int AS n,min(low)::text AS lo,max(high)::text AS hi FROM {table} b
 WHERE b.sha256='{sha}' AND b.symbol=g.s AND b.bar_at BETWEEN g.t+interval '1 minute' AND g.t+interval '60 minutes'
 AND b.bar_at>='{a}'::timestamptz AND b.bar_at<'{b}'::timestamptz) f
 )
 SELECT (t AT TIME ZONE 'America/New_York')::date::text AS day,jsonb_agg(r ORDER BY t,s) AS refs FROM refs GROUP BY 1 ORDER BY 1"""

def prepare(base,extra):
    if digest(base)!=V10_HASH:raise ValueError("V10 evidence digest mismatch")
    rows=v10.prepare(base)
    base_by={(time(r[0]),r[1]):r for r in base}
    expected=set(v10.grid());lookup={}
    for r in extra:
        if len(r)!=len(FIELDS):raise ValueError("Invalid path evidence")
        k=(time(r[0]),r[1])
        if k not in expected or k in lookup:raise ValueError("Duplicate or outside development")
        lookup[k]=dict(zip(FIELDS,r))
    if set(lookup)!=expected:raise ValueError("Incomplete grid")
    out=[]
    for r in rows:
        key=time(r["t"]),r["symbol"];p=lookup[key];b=base_by[key]
        if p["pre_n"]!=30:continue
        hi,lo,c2=map(number,(p["pre_hi"],p["pre_lo"],b[4]))
        if not 0<lo<=c2<=hi or not 0<=p["pre_down"]<=30:raise ValueError("Invalid pre-path")
        x=list(r["x"])+[float(100*(hi/lo-1)),float(100*(c2/hi-1)),p["pre_down"]/30]
        mae=mfe=tail=None
        # Selection never reads these future fields, including completeness.
        if p["future_n"]==60 and r["entry"] is not None and r["exit"] is not None:
            l,h,e,z=map(number,(p["future_low"],p["future_high"],r["entry"],r["exit"]))
            if not 0<l<=e<=h or z<=0:raise ValueError("Invalid future path")
            mae=float(100*(min(l,e,z)/e-1));mfe=float(100*(max(h,e,z)/e-1))
            tail=int(mae<=TAIL)
        out.append(dict(r,x_risk=x,mae=mae,mfe=mfe,tail=tail))
    return out

def sigmoid(x):
    return 1/(1+math.exp(-max(-35.,min(35.,x))))

def fit_risk(rows,cutoff):
    train=[r for r in rows if time(r["exit_at"])<cutoff and r["tail"] is not None]
    if len(train)<200 or len({r["tail"] for r in train})<2:raise ValueError("Insufficient prior risk labels")
    cols=list(zip(*(r["x_risk"] for r in train)))
    mu=[mean(c) for c in cols];sd=[max(pstdev(c),1e-8) for c in cols]
    xs=[[1.]+[max(-5.,min(5.,(v-m)/s)) for v,m,s in zip(r["x_risk"],mu,sd)] for r in train]
    ys=[r["tail"] for r in train];rate=mean(ys);w=[math.log(rate/(1-rate))]+[0.]*len(FEATURES)
    # Fixed deterministic full-batch logistic regression, L2 .1, 150 steps.
    for _ in range(150):
        g=[0.]*len(w)
        for x,y in zip(xs,ys):
            d=sigmoid(sum(a*b for a,b in zip(w,x)))-y
            for i,v in enumerate(x):g[i]+=d*v
        w=[v-.2*(g[i]/len(xs)+(.1*v if i else 0.)) for i,v in enumerate(w)]
    return dict(mean=mu,sd=sd,coeff=w,n=len(train),rate=rate,last_exit=max(r["exit_at"] for r in train))

def risk(r,m):
    x=[1.]+[max(-5.,min(5.,(v-u)/s)) for v,u,s in zip(r["x_risk"],m["mean"],m["sd"])]
    return sigmoid(sum(a*b for a,b in zip(x,m["coeff"])))

def auc(rs):
    valid=sorted((r["risk"],r["tail"]) for r in rs if r["tail"] is not None)
    pos=sum(y for _,y in valid);neg=len(valid)-pos
    if not pos or not neg:return None
    rank_sum=0.;i=0
    while i<len(valid):
        j=i+1
        while j<len(valid) and valid[j][0]==valid[i][0]:j+=1
        rank_sum+=sum(y for _,y in valid[i:j])*(i+j+1)/2
        i=j
    return (rank_sum-pos*(pos+1)/2)/(pos*neg)

def calibration(rs,base):
    valid=[r for r in rs if r["tail"] is not None]
    return dict(n=len(valid),unknown=len(rs)-len(valid),events=sum(r["tail"] for r in valid),
        auc=auc(valid),brier=mean((r["risk"]-r["tail"])**2 for r in valid) if valid else None,
        baseline_brier=mean((base-r["tail"])**2 for r in valid) if valid else None)

def metrics(rs):
    m=v10.metrics(rs);known=[r for r in rs if r["tail"] is not None]
    m.update(tail_known=len(known),tail_unknown=len(rs)-len(known),tail_events=sum(r["tail"] for r in known),
      tail_rate=mean(r["tail"] for r in known) if known else None,
      mean_mae=mean(r["mae"] for r in known) if known else None,worst_mae=min((r["mae"] for r in known),default=None))
    return m

def choose(rows,ret_model,risk_model,prior_ok):
    groups=defaultdict(list)
    for r in rows:
        groups[r["t"]].append(dict(r,score=v10.score(r,ret_model),risk=risk(r,risk_model)))
    paths={k:[] for k in ("top1","risk_veto","risk_adjusted","stress","gated","all")}
    for rs in groups.values():
        top=min(rs,key=lambda r:(-r["score"],r["symbol"]))
        adjusted=min(rs,key=lambda r:(-(r["score"]-RISK_PENALTY*r["risk"]),r["symbol"]))
        paths["top1"].append(top);paths["risk_adjusted"].append(adjusted);paths["all"]+=rs
        if top["risk"]<=RISK_CEILING:paths["risk_veto"].append(top)
        if adjusted["score"]-RISK_PENALTY*adjusted["risk"]>.5 and adjusted["risk"]<=RISK_CEILING:
            paths["stress"].append(adjusted)
            if prior_ok:paths["gated"].append(adjusted)
    return paths

def evaluate(base,extra):
    rows=prepare(base,extra);folds=[];outer=defaultdict(list);prior_ok=False
    for a,b in zip(v10.FOLDS,v10.FOLDS[1:]):
        cutoff=datetime(a.year,a.month,a.day,tzinfo=v10.NY)
        ret=v10.fit(rows,cutoff);rm=fit_risk(rows,cutoff)
        test=[r for r in rows if a<=time(r["t"]).astimezone(v10.NY).date()<b]
        paths=choose(test,ret,rm,prior_ok);m={k:metrics(rs) for k,rs in paths.items()}
        cal=calibration(paths["all"],rm["rate"])
        folds.append(dict(start=str(a),end=str(b),return_model=ret,risk_model=rm,prior_gate=prior_ok,metrics=m,calibration=cal))
        prior_ok=v10.qualify(m["stress"]) and not m["stress"]["tail_unknown"] and cal["auc"] is not None and cal["auc"]>.5 and cal["brier"]<cal["baseline_brier"]
        if a.month>=9:
            for k,rs in paths.items():outer[k]+=rs
    agg={k:metrics(rs) for k,rs in outer.items()};m=agg["gated"];blocks=["bar_reference_not_executable"]
    if m["entered"]<50:blocks.append("insufficient_admissions")
    if m["days"]<15:blocks.append("insufficient_dates")
    if m["max_share"]>.4:blocks.append("concentration")
    if m["missing_entry"] or m["unresolved"] or m["tail_unknown"]:blocks.append("unresolved")
    if any(f["metrics"]["gated"]["entered"]==0 for f in folds[1:]):blocks.append("inactive_fold")
    for c,n in m["net"].items():
        if n is None or n<=0:blocks.append("nonpositive_"+c)
    portfolios={}
    for k,rs in outer.items():
        if k=="all":continue
        cs=[Candidate(r["t"]+r["symbol"],r["symbol"],time(r["entry_at"]),time(r["exit_at"]) if r["y"] is not None else None,
                number(r["y"]) if r["y"] is not None else None) for r in rs if r["entry"] is not None]
        portfolios[k]={str(c):simulate(cs,time("2026-11-01T00:00:00Z"),cost_pct=str(c)) for c in COSTS}
    # Same-clock forced-rank paired comparison; abstention comparison not causal.
    x={r["t"]:r for r in outer["top1"]};pairs=[(x[r["t"]],r) for r in outer["risk_adjusted"] if r["t"] in x]
    known=[(a,b) for a,b in pairs if a["tail"] is not None and b["tail"] is not None]
    matched=dict(n=len(known),changed_symbol=sum(a["symbol"]!=b["symbol"] for a,b in known),
       old_tail_events=sum(a["tail"] for a,b in known),new_tail_events=sum(b["tail"] for a,b in known),
       gross_delta=mean(b["y"]-a["y"] for a,b in known) if known else None)
    paths={k:[[r["t"],r["symbol"],r["score"],r["risk"],r["entry"],r["exit"],r["y"],r["mae"],r["mfe"],r["tail"]] for r in rs] for k,rs in outer.items() if k!="all"}
    return dict(grid_rows=len(extra),eligible=len(rows),risk_labels=sum(r["tail"] is not None for r in rows),
      base_hash=digest(base),extra_hash=digest(extra),features=FEATURES,folds=folds,outer=agg,matched=matched,portfolio=portfolios,paths=paths,
      gate=dict(blocks=blocks,development_gate_pass=False,promotion_eligible=False),actual_fills=False,actual_costs=False,holdout_accessed=False,promotion_eligible=False)

if __name__=="__main__":
    import sys
    from pathlib import Path
    print(json.dumps(evaluate(*(json.loads(Path(p).read_text()) for p in sys.argv[1:3])),allow_nan=False))
