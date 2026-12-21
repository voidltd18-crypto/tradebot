"""Descriptive uncertainty/cost audit of existing V16 paths; no new selection."""
import json,random
from collections import defaultdict
from statistics import mean
from .portfolio import time
from .liquidity_v14 import NY,digest
from .market_intelligence_v7 import COST_PROXY

COSTS=(0.,COST_PROXY,.05,.1,.2,.5)
MODES=("all","original_approved","supported","shrunk_positive","shrunk_stress")
DRAWS=10000
SEED=1701

def clustered(rows,period,draws=DRAWS):
    if period not in ("day","week") or draws<1:raise ValueError("Invalid bootstrap")
    by=defaultdict(list)
    for r in rows:
        if not r["admitted"] or r["quote_return_pct"] is None:continue
        d=time(r["decision_at"]).astimezone(NY).date()
        key=d.isoformat() if period=="day" else d.isocalendar()[:2]
        by[key].append(r["quote_return_pct"])
    blocks=[(sum(v),len(v)) for _,v in sorted(by.items())]
    if len(blocks)<2:return dict(clusters=len(blocks),interval=None)
    rng=random.Random(SEED);means=[]
    for _ in range(draws):
        picked=rng.choices(blocks,k=len(blocks))
        means.append(sum(s for s,_ in picked)/sum(n for _,n in picked))
    means.sort()
    lo,hi=means[int(.025*(draws-1))],means[int(.975*(draws-1))]
    return dict(clusters=len(blocks),quote_mean_interval=[lo,hi],
                residual_02_interval=[lo-.2,hi-.2],
                resample_fraction_positive={str(c):sum(v>c for v in means)/len(means) for c in COSTS})

def audit(rows):
    intended=sum(r["intended"] for r in rows)
    entered=[r for r in rows if r["admitted"]]
    known=[r["quote_return_pct"] for r in entered if r["quote_return_pct"] is not None]
    missing_exit=len(entered)-len(known)
    # Hypothetical imputation purely for sensitivity; not actual bounds.
    scenarios={str(x): (sum(known)+missing_exit*x)/len(entered) if entered else None for x in (-3.,-1.,0.,1.,3.)}
    return dict(intended=intended,entered=len(entered),resolved=len(known),missing_entry=intended-len(entered),
                missing_exit=missing_exit,break_even_residual_pct=mean(known) if known else None,
                residual_cost_sensitivity={str(c):dict(mean_net_pct=mean(x-c for x in known) if known else None,
                    wins=sum(x>c for x in known)) for c in COSTS},
                hypothetical_missing_exit_quote_mean=scenarios,
                bootstrap_day=clustered(rows,"day"),bootstrap_week=clustered(rows,"week"))

def evaluate(v16):
    if v16.get("holdout_accessed") is not False or v16.get("promotion_eligible") is not False:raise ValueError("Unapproved source")
    results={}
    for k in MODES:
        rows=v16["paths"][k]
        if any(not "2026-09-01T00:00:00"<=time(r["decision_at"]).astimezone(NY).isoformat()[:19]<"2026-11-01T00:00:00" for r in rows):
            raise ValueError("Outside development outer months")
        results[k]=audit(rows)
    return dict(v16_corpus_sha256=v16["corpus_sha256"],v16_dedup_sha256=v16["dedup_sha256"],
                paths_sha256=digest(v16["paths"]),costs=COSTS,draws=DRAWS,seed=SEED,
                results=results,descriptive_posthoc=True,dependent_dates=True,
                actual_fills=False,actual_costs=False,promotion_eligible=False,holdout_accessed=False)

if __name__=="__main__":
    import sys
    from pathlib import Path
    print(json.dumps(evaluate(json.loads(Path(sys.argv[1]).read_text())),allow_nan=False))
