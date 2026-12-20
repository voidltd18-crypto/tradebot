"""Conservative exploratory evidence gate; cannot authorize live trading."""
from collections import Counter
from math import isfinite

# Proposed research screening floors, not optimized on the observed returns.
MIN_SELECTED=50
MIN_DAYS=15
MAX_SYMBOL_SHARE=.40
MIN_SELECTED_FOLDS=2

def assess(result):
    selected=result["selected"]
    days=Counter(r["decision_at"][:10] for r in selected)
    symbols=Counter(r["symbol"] for r in selected)
    n=len(selected)
    stress=result["pooled"]["challenger"]["costs"]["0.5"]["mean_net_pct"]
    normal=result["pooled"]["challenger"]["costs"]["0.2"]["mean_net_pct"]
    folds=sum(f.get("challenger",{}).get("selected",0)>0 for f in result["folds"])
    if result["pooled"]["challenger"]["selected"]!=n:
        raise ValueError("Inconsistent selected count")
    concentration=max(symbols.values(),default=0)/n if n else 0.
    blocks=[]
    if n<MIN_SELECTED: blocks.append("insufficient_selected_opportunities")
    if len(days)<MIN_DAYS: blocks.append("insufficient_distinct_days")
    if folds<MIN_SELECTED_FOLDS: blocks.append("insufficient_active_folds")
    if concentration>MAX_SYMBOL_SHARE: blocks.append("symbol_concentration")
    if normal is None or not isfinite(normal) or normal<=0: blocks.append("nonpositive_base_cost_return")
    if stress is None or not isfinite(stress) or stress<=0: blocks.append("nonpositive_stress_cost_return")
    if result["pooled"]["challenger"]["unresolved"]>0: blocks.append("unresolved_labels")
    return dict(selected=n,days=len(days),symbols=dict(symbols),max_symbol_share=concentration,
                active_folds=folds,base_mean_net_pct=normal,stress_mean_net_pct=stress,
                proposed_research_screen_pass=not blocks,blocks=blocks,
                promotion_eligible=False,requires_independent_validation=True,
                thresholds=dict(min_selected=MIN_SELECTED,min_days=MIN_DAYS,
                                max_symbol_share=MAX_SYMBOL_SHARE,min_active_folds=MIN_SELECTED_FOLDS))
