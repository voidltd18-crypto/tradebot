"""Predeclared broader development cohort and causal robustness challenger.

No order submission, production config, or independent holdout access.
"""
from collections import Counter
from statistics import median
from .alpaca_history import SYMBOLS
from .expanded_training import END_V2, partition
from .spaced_training import digest, validate_cohort, rederive_rows, fetch_evidence
from .market_features import fit, stats
from .research_gate import assess
from .portfolio import time
from datetime import timedelta

UNIVERSE=tuple(sorted(set(SYMBOLS)|{"AMZN","GIS","HOOD","MU","QCOM","SOXL"}))
SHA="4c96dd43c76b68a6e405163368ce193b4f7f821a83495ca37d3e951313bf8209"
MONTHS=("jul_aug","sep","oct")

def split(r):
    m=r["decision_at"][:7]
    return {"2026-07":"jul_aug","2026-08":"jul_aug","2026-09":"sep","2026-10":"oct"}[m]

def blocks(rows):
    if len(rows)!=1925 or digest(rows)!=SHA: raise ValueError("Broad cohort mismatch")
    validate_cohort(rows,frozen=False,end=END_V2,universe=UNIVERSE)
    original=partition([r for r in rows if r["symbol"] in SYMBOLS])
    extra={k:[r for r in rows if r["symbol"] not in SYMBOLS and split(r)==k] for k in MONTHS}
    return original,extra

def fetch_extra(rows,name,**kwargs):
    _,extra=blocks(rows)
    return fetch_evidence(extra[name],frozen=False,end=END_V2,universe=UNIVERSE,**kwargs)

def report(rows):
    matched=[r for r in rows if r["gross_return_pct"] is not None]
    return dict(selected=len(rows),unresolved=len(rows)-len(matched),**stats(matched))

def predict(rows,coef):
    return [r|{"score":sum(x*w for x,w in zip(r["x"],coef))} for r in rows if r["x"] is not None]

def admissible_training(rows):
    return [r for r in rows if r["x"] is not None and r["gross_return_pct"] is not None]

def learn_regimes(train):
    """Inner chronological validation: early fit, late validation, no outer data."""
    dates=sorted({r["date"] for r in train})
    cut=dates[len(dates)//2]
    early=[r for r in train if r["date"]<cut and time(r["decision_at"])+timedelta(minutes=61)<time(cut+"T00:00:00Z")]
    late=[r for r in train if r["date"]>=cut]
    if len(early)<25 or not late: raise ValueError("Insufficient inner chronological samples")
    boundary=median(r["x"][3] for r in early)
    scores=predict(late,fit(early))
    def regime(r): return "high" if r["x"][3]>boundary else "low"
    reports={k:report([r for r in scores if r["score"]>.2 and regime(r)==k]) for k in ("low","high")}
    allowed=[k for k,v in reports.items() if v["n"]>=5 and v["costs"]["0.5"]["mean_net_pct"]>0]
    return boundary,allowed,reports

def select_robust(predictions,boundary,allowed,*,daily=None,weekly=None):
    """Causal arrival-order cap: one symbol per UTC session, two per ISO week.
    An accepted opportunity consumes capacity even if its outcome is missing.
    """
    daily=set() if daily is None else daily
    weekly=Counter() if weekly is None else weekly
    picked=[]; rejected=Counter()
    for r in sorted(predictions,key=lambda r:(time(r["decision_at"]),int(r["decision_id"]))):
        if r["score"]<=.2: rejected["score"]+=1; continue
        regime="high" if r["x"][3]>boundary else "low"
        if regime not in allowed: rejected["regime"]+=1; continue
        day=(r["symbol"],r["date"]); iso=time(r["decision_at"]).isocalendar(); week=(r["symbol"],iso.year,iso.week)
        if day in daily or weekly[week]>=2: rejected["concentration_cap"]+=1; continue
        picked.append(r); daily.add(day); weekly[week]+=1
    return picked,dict(rejected)

def evaluate(rows,original_evidence,extra_evidence):
    original,extra=blocks(rows)
    data={k:rederive_rows(original[k],original_evidence[k],frozen=False,end=END_V2)+
        rederive_rows(extra[k],extra_evidence[k],frozen=False,end=END_V2,universe=UNIVERSE) for k in MONTHS}
    folds=[]; all_pred=[]; selected=[]; base=[]; capped=[]; daily=set(); weekly=Counter(); cap_days=set(); cap_weeks=Counter()
    for train_names,k in ((("jul_aug",),"sep"),(("jul_aug","sep"),"oct")):
        train=admissible_training([r for key in train_names for r in data[key]])
        ev=data[k]
        first=min(time(r["decision_at"]) for r in ev)
        if any(time(r["decision_at"])+timedelta(minutes=61)>=first for r in train): raise ValueError("Fold overlap")
        coef=fit(train); pred=predict(ev,coef)
        boundary,allowed,inner=learn_regimes(train)
        picked,rejected=select_robust(pred,boundary,allowed,daily=daily,weekly=weekly)
        baseline=[r for r in pred if r["score"]>.2]
        cap_only,cap_rejected=select_robust(pred,boundary,["low","high"],daily=cap_days,weekly=cap_weeks)
        selected+=picked; base+=baseline; capped+=cap_only; all_pred+=pred
        folds.append(dict(name=k,train_n=len(train),evaluation_n=len(ev),scored=len(pred),
            coefficients=coef,volatility_boundary=boundary,allowed_regimes=allowed,inner=inner,rejected=rejected,cap_rejected=cap_rejected,
            challenger=report(picked),broad_baseline=report(baseline),cap_only=report(cap_only),
            original=report([r for r in pred if r["original_decision"]=="APPROVED"]),all_available=report(pred)))
    result=dict(cohort_n=len(rows),folds=folds,selected=selected,baseline_selected=base,cap_selected=capped,
      pooled=dict(challenger=report(selected),broad_baseline=report(base),cap_only=report(capped),all_available=report(all_pred),
                  original=report([r for r in all_pred if r["original_decision"]=="APPROVED"])),
      holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)
    result["gate"]=assess(result)
    result["cap_gate"]=assess(dict(selected=capped,pooled={"challenger":result["pooled"]["cap_only"]},
        folds=[{"challenger":f["cap_only"]} for f in folds]))
    result["baseline_gate"]=assess(dict(selected=base,pooled={"challenger":result["pooled"]["broad_baseline"]},
        folds=[{"challenger":f["broad_baseline"]} for f in folds]))
    return result
