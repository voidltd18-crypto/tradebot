"""Risk diagnostics for the frozen quote-timing development replay.

Paired date bootstrap is descriptive, not independent statistical validation.
A missing exit is unresolved, not a zero return or an excluded opportunity.
"""
from collections import defaultdict
from random import Random
from statistics import mean
from math import isfinite

def paired_risk(chosen,baseline,*,seed=20261221,repetitions=10000):
    a={str(r["decision_id"]):r for r in chosen}
    b={str(r["decision_id"]):r for r in baseline}
    if len(a)!=len(chosen) or len(b)!=len(baseline) or set(a)!=set(b):
        raise ValueError("Inconsistent candidate membership")
    days=defaultdict(list); unresolved=0
    for i,r in a.items():
        s=b[i]
        if r["decision_at"]!=s["decision_at"] or r["symbol"]!=s["symbol"]:raise ValueError("Candidate mismatch")
        x,y=r["quote_return_pct"],s["quote_return_pct"]
        if x is None or y is None:unresolved+=1;continue
        if not isfinite(x) or not isfinite(y):raise ValueError("Nonfinite return")
        days[r["decision_at"][:10]].append((x,y))
    blocks=list(days.values())
    if not blocks:return dict(paired=0,unresolved=unresolved,days=0,mean_delta_pct=None,interval=None)
    vals=[(x-y) for block in blocks for x,y in block]
    rng=Random(seed);sim=[]
    for _ in range(repetitions):
        sim.append(mean(x-y for block in rng.choices(blocks,k=len(blocks)) for x,y in block))
    sim.sort()
    return dict(paired=len(vals),unresolved=unresolved,days=len(blocks),mean_delta_pct=mean(vals),
                interval=[sim[int(.025*(repetitions-1))],sim[int(.975*(repetitions-1))]],
                fraction_positive=sum(v>0 for v in sim)/repetitions,
                seed=seed,repetitions=repetitions,
                limitations="descriptive paired selected-date resampling; serial dependence and model selection not captured")

def quote_gate(result):
    """Strict gate: historical quote references must cover every selected opportunity."""
    r=result["chosen"]; rows=result["selected"]
    if r["selected"]!=len(rows):raise ValueError("Selected count mismatch")
    if len({str(v["decision_id"]) for v in rows})!=len(rows):raise ValueError("Duplicate selection")
    days={v["decision_at"][:10] for v in rows}
    symbols=defaultdict(int)
    for v in rows:symbols[v["symbol"]]+=1
    active=sum(f["chosen"]["selected"]>0 for f in result["folds"])
    blocks=[]
    if len(rows)<50:blocks.append("insufficient_selected_opportunities")
    if len(days)<15:blocks.append("insufficient_distinct_days")
    if active<2:blocks.append("insufficient_active_folds")
    max_share=max(symbols.values(),default=0)/len(rows) if rows else 0.
    if max_share>.4:blocks.append("symbol_concentration")
    if r["unresolved"]:blocks.append("unresolved_quote_pairs")
    for c,label in (("0.2","nonpositive_base_residual_return"),("0.5","nonpositive_stress_residual_return")):
        value=r["costs"][c]["mean_net_pct"]
        if value is None or not isfinite(value) or value<=0:blocks.append(label)
    return dict(selected=len(rows),days=len(days),active_folds=active,max_symbol_share=max_share,blocks=blocks,
                development_gate_pass=not blocks,promotion_eligible=False,independent_validation_required=True)
