"""V20 development-only risk-normalized rank and prequential calibration.

All April–October dates are reused research data. Never reads November–December,
broker credentials, actual orders, or execution endpoints. One fixed challenger.
"""
from collections import Counter, defaultdict
from datetime import date, datetime
from math import sqrt, isfinite
from statistics import mean, correlation
from . import model_v10 as base, model_v18 as early
from .portfolio import Candidate,number,simulate,time
from .spaced_training import digest

EARLY_HASH="4ed43d80f32c1ea4e085da102a5385274e0cef7759ae056a67439880ab5a47dc"
LATE_HASH="56b9c22efcac9d747f480c6d00608e11c7ecc04020b7049aeb6b94d70f68a283"
MONTHS=tuple(date(2026,m,1) for m in range(5,12))
RANGE_FLOOR=.10  # percentage points; avoid dividing by near-zero range
STRESS=.5        # inherited, estimated round-trip cost in percentage points
MIN_COUNT=50
MIN_DAYS=15
MAX_SHARE=.4
MAX_PER_DAY=2
Z=1.96           # heuristic clustered lower bound, not future confidence guarantee

def local_day(r):return time(r["t"]).astimezone(base.NY).date()
def risk_units(r):
    x=float(r["x"][3])
    if not isfinite(x) or x<0:raise ValueError("Invalid completed range")
    return max(x,RANGE_FLOOR)

def normalize(r):
    return dict(r,y=r["y"]/risk_units(r) if r["y"] is not None else None)

def fit(rows,cutoff):
    # Only outcomes settled strictly before cutoff enter either model.
    return base.fit([normalize(r) for r in rows if time(r["exit_at"])<cutoff],cutoff)

def ranked(rows,plain,normalized):
    groups=defaultdict(list)
    for r in rows:
        unit=base.score(r,normalized)
        groups[r["t"]].append(dict(r,score=base.score(r,plain),risk_normalized_score=unit,
                                   implied_gross=unit*risk_units(r)))
    old=[];new=[]
    for _,rs in sorted(groups.items()):
        old.append(min(rs,key=lambda r:(-r["score"],r["symbol"])))
        new.append(min(rs,key=lambda r:(-r["risk_normalized_score"],r["symbol"])))
    return old,new

def calibration(history,cutoff):
    # Only previously emitted high-score picks with elapsed outcome horizon,
    # never use current-fold outcomes. Do not exclude missing quote/bar references.
    prior=[r for r in history if time(r["exit_at"])<cutoff and r["implied_gross"]>STRESS]
    count=len(prior);complete=[r for r in prior if r["entry"] is not None and r["y"] is not None]
    groups=defaultdict(list)
    for r in complete:groups[local_day(r)].append(r["y"])
    n=len(complete);days=len(groups)
    symbols=Counter(r["symbol"] for r in prior)
    concentration=max(symbols.values(),default=0)/count if count else 0
    avg=mean(r["y"] for r in complete) if complete else None
    # Clustered SE of fill-weighted mean, day as cluster; descriptive,
    # does not guarantee exchangeability, independence or future profit.
    se=None;lower=None
    if days>=2:
        ss=sum((sum(v)-len(v)*avg)**2 for v in groups.values())
        se=sqrt(days/(days-1)*ss)/n
        lower=avg-Z*se
    reasons=[]
    if count<MIN_COUNT:reasons.append("insufficient_prior_high_score_count")
    if days<MIN_DAYS:reasons.append("insufficient_prior_resolved_dates")
    if n!=count:reasons.append("unresolved_prior_reference")
    if concentration>MAX_SHARE:reasons.append("prior_symbol_concentration")
    if lower is None or lower<=STRESS:reasons.append("prior_lower_mean_not_above_cost")
    return dict(intended=count,resolved=n,days=days,max_share=concentration,gross_mean=avg,
                day_cluster_se=se,lower_gross=lower,lower_net_stress=lower-STRESS if lower is not None else None,
                eligible=not reasons,reasons=reasons)

def admit(candidates,cal):
    paths={"normalized_high":[],"concentration_capped":[],"calibrated":[]}
    counts=Counter()
    for r in sorted(candidates,key=lambda r:(time(r["t"]),r["symbol"])):
        if r["implied_gross"]<=STRESS:continue
        paths["normalized_high"].append(r)
        k=local_day(r),r["symbol"]
        if counts[k]>=MAX_PER_DAY:continue
        counts[k]+=1
        paths["concentration_capped"].append(r)
        if cal["eligible"]:paths["calibrated"].append(r)
    return paths

def diagnostic(rs,key):
    paired=[r for r in rs if r["y"] is not None and r["entry"] is not None]
    if len(paired)>1:
        pred=[r[key] for r in paired];actual=[r["y"] for r in paired]
        corr=correlation(pred,actual) if max(pred)>min(pred) and max(actual)>min(actual) else None
    else:corr=None
    return dict(mean_forecast=mean(r[key] for r in paired) if paired else None,
                mean_actual=mean(r["y"] for r in paired) if paired else None,
                forecast_actual_correlation=corr,
                symbol_counts=dict(Counter(r["symbol"] for r in rs)))

def evaluate(a,b):
    if digest(a)!=EARLY_HASH or digest(b)!=LATE_HASH:raise ValueError("Development source digest mismatch")
    rows=early.prepare(a)+base.prepare(b)
    if len({(time(r["t"]),r["symbol"]) for r in rows})!=len(rows):raise ValueError("Duplicate cross-archive identity")
    previous=[];folds=[];pooled=defaultdict(list)
    for start,end in zip(MONTHS,MONTHS[1:]):
        cutoff=datetime(start.year,start.month,1,tzinfo=base.NY)
        m0=base.fit(rows,cutoff);m1=fit(rows,cutoff)
        test=[r for r in rows if start<=local_day(r)<end]
        old,new=ranked(test,m0,m1)
        cal=calibration(previous,cutoff)
        paths={"original_top1":old,"original_high":[r for r in old if r["score"]>STRESS],
               "normalized_top1":new,**admit(new,cal)}
        per={k:base.metrics(v) for k,v in paths.items()}
        folds.append(dict(start=str(start),end_exclusive=str(end),train_n=m0["n"],latest_train_exit=m0["last_exit"],
                          model=m1,calibration=cal,metrics=per,
                          original_diagnostic=diagnostic(old,"score"),normalized_diagnostic=diagnostic(new,"implied_gross")))
        for k,v in paths.items():pooled[k]+=v
        previous+=new
    agg={k:base.metrics(v) for k,v in pooled.items()}
    portfolios={}
    for k,v in pooled.items():
        cs=[Candidate(r["t"]+r["symbol"],r["symbol"],time(r["entry_at"]),time(r["exit_at"]) if r["y"] is not None else None,
                      number(r["y"]) if r["y"] is not None else None) for r in v if r["entry"] is not None]
        portfolios[k]={str(c):simulate(cs,time("2026-11-01T00:00:00Z"),cost_pct=str(c)) for c in base.COSTS}
    return dict(source_hashes=[EARLY_HASH,LATE_HASH],prepared=len(rows),folds=folds,aggregate=agg,portfolio=portfolios,
                original_diagnostic=diagnostic(pooled["original_top1"],"score"),
                normalized_diagnostic=diagnostic(pooled["normalized_top1"],"implied_gross"),
                blocks=["reused_development_dates","bar_reference_not_executable","retrospective_universe_selection"],
                development_gate_pass=False,promotion_eligible=False,holdout_accessed=False,actual_fills=False,actual_costs=False)

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    print(json.dumps(evaluate(*[json.loads(Path(p).read_text()) for p in sys.argv[1:]]),allow_nan=False))
