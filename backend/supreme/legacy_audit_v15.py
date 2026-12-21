"""V15 diagnostic only: precision-safe scanner lineage and score association.
No model fitting, threshold optimization, orders, network or holdout.
"""
import json,math
from collections import Counter
from statistics import mean,median
from .liquidity_v14 import prepare,digest
from .portfolio import time,number

FIELDS=("confidence","quality","momentum","pullback","spread","historical_samples",
        "historical_win_rate","historical_profit_factor","historical_expectancy_pct")
SCORES=("confidence","quality","momentum","historical_win_rate","historical_profit_factor","historical_expectancy_pct")

def reconcile(evidence,legacy):
    plan=prepare(evidence)
    by={}
    for r in legacy:
        i=r["decision_id"]
        if i in by:raise ValueError("Ambiguous source ID")
        by[i]=r
    if set(by)!={r["decision_id"] for r in plan}:raise ValueError("Incomplete or unexpected legacy source")
    out=[]
    for p in plan:
        r=by[p["decision_id"]];a,b=time(p["decision_at"]),time(r["decision_at"])
        if b.replace(microsecond=b.microsecond//1000*1000)!=a or p["symbol"]!=r["symbol"] or p["original_decision"]!=r["original_decision"]:
            raise ValueError("Source identity mismatch")
        vals={k:float(number(r[k])) if r[k] is not None else None for k in FIELDS}
        out.append(p|vals|dict(timestamp_delta_us=round((b-a).total_seconds()*1e6)))
    return out

def ranks(x):
    idx=sorted(range(len(x)),key=x.__getitem__);out=[0.]*len(x);i=0
    while i<len(idx):
        j=i+1
        while j<len(idx) and x[idx[j]]==x[idx[i]]:j+=1
        for k in idx[i:j]:out[k]=(i+j-1)/2
        i=j
    return out

def spearman(pairs):
    if len(pairs)<3:return None
    ar,br=(ranks(list(x)) for x in zip(*pairs))
    ma,mb=mean(ar),mean(br)
    aa=sum((a-ma)**2 for a in ar);bb=sum((b-mb)**2 for b in br)
    return sum((a-ma)*(b-mb) for a,b in zip(ar,br))/math.sqrt(aa*bb) if aa and bb else None

def summarize(rows):
    def subset_score(r,k):
        return r[k] is not None and (not k.startswith("historical_") or (r["historical_samples"] or 0)>0)
    out={}
    for k in SCORES:
        vals=[r[k] for r in rows if subset_score(r,k)]
        pairs=[(r[k],r["y"]) for r in rows if subset_score(r,k) and r["y"] is not None]
        out[k]=dict(available=len(vals),distinct=len(set(vals)),median=median(vals) if vals else None,
                    min=min(vals,default=None),max=max(vals,default=None),paired=len(pairs),spearman=spearman(pairs))
    # Fixed confidence bands; diagnostics only, not a probability calibration claim.
    bands={}
    for name,lo,hi in (("0-.5",0,.5),(".5-.7",.5,.7),(".7-.9",.7,.9),(".9-1",.9,1.000001)):
        group=[r for r in rows if r["confidence"] is not None and lo<=r["confidence"]<hi]
        y=[r["y"] for r in group if r["y"] is not None]
        bands[name]=dict(n=len(group),resolved=len(y),mean_quote=mean(y) if y else None,
                         net_stress=mean(v-.5 for v in y) if y else None)
    return dict(n=len(rows),resolved=sum(r["y"] is not None for r in rows),score_association=out,confidence_bands=bands,
                historical_samples_positive=sum((r["historical_samples"] or 0)>0 for r in rows),
                confidence_outside_01=sum(r["confidence"] is not None and not 0<=r["confidence"]<=1 for r in rows))

def evaluate(evidence,legacy):
    rows=reconcile(evidence,legacy)
    return dict(evidence_sha256=evidence["evidence_sha256"],legacy_sha256=digest(legacy),
                reconciled=len(rows),timestamp_delta_us_max=max(r["timestamp_delta_us"] for r in rows),
                exact_microsecond=sum(not r["timestamp_delta_us"] for r in rows),
                folds={f:summarize([r for r in rows if r["fold"]==f]) for f in ("inner","sep","oct")},
                outer=summarize([r for r in rows if r["fold"] in ("sep","oct")]),
                diagnostic_only=True,point_in_time_input_lineage_verified=False,
                actual_fills=False,actual_costs=False,promotion_eligible=False,holdout_accessed=False)

if __name__=="__main__":
    import sys
    from pathlib import Path
    print(json.dumps(evaluate(*(json.loads(Path(p).read_text()) for p in sys.argv[1:3])),allow_nan=False))
