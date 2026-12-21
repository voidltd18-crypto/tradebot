"""Frozen same-universe pre-November development experiment, not a holdout."""
import json
import sys
from collections import Counter
from .portfolio import time
from .spaced_training import digest, validate_cohort, fetch_evidence, rederive_rows
from .market_features import fit, stats
from .recover_spaced_cohort import reconstruct

END_V2=time("2026-11-01T00:00:00Z")
COHORT_V2="55c83f4559178775862d3e8db805b8b403190f81fd9e3b162f580c5535fe1317"
PARTS=(
 ("jul_aug",463,"a0d4fcbe226ae8e6f150793b81963bfa5209859b9dc9fe1782954beb65beffa8"),
 ("sep",547,"b6a9d5e4854bd69a5d183ddd5c761bd46eee8e8b1d6a7cc0491dcc2643335f54"),
 ("oct",424,"7a2b1819549971f872f0eb0a79eb8f08c72d1d81e4ceda7fecc1099a33d8c1ba"))

def partition(rows):
    if len(rows)!=1434 or digest(rows)!=COHORT_V2: raise ValueError("Frozen expanded cohort mismatch")
    validate_cohort(rows,frozen=False,end=END_V2)
    out={}; i=0
    for name,n,sha in PARTS:
        part=rows[i:i+n]; i+=n
        if digest(part)!=sha: raise ValueError("Frozen block mismatch")
        out[name]=part
    return out

def fetch_block(rows,name,**kwargs):
    part=partition(rows)[name]
    return fetch_evidence(part,frozen=False,end=END_V2,**kwargs)

def evaluate_development(rows,evidence):
    parts=partition(rows)
    if set(evidence)!=set(parts): raise ValueError("Missing or unexpected block")
    data={name:rederive_rows(part,evidence[name],frozen=False,end=END_V2) for name,part in parts.items()}
    folds=[]; predictions=[]
    def report(p):
        matched=[r for r in p if r["gross_return_pct"] is not None]
        return dict(selected=len(p),unresolved=len(p)-len(matched),**stats(matched))
    def compare(p):
        return dict(all_available=report(p),original=report([r for r in p if r["original_decision"]=="APPROVED"]),
                    challenger=report([r for r in p if r["score"]>.2]))
    for train_names,name in ((("jul_aug",),"sep"),(("jul_aug","sep"),"oct")):
        train=[r for k in train_names for r in data[k] if r["x"] is not None and r["gross_return_pct"] is not None]
        ev=data[name]
        if not train or max(r["date"] for r in train)>=min(r["date"] for r in ev): raise ValueError("Fold overlap")
        co=fit(train)
        p=[r|{"score":sum(x*w for x,w in zip(r["x"],co))} for r in ev if r["x"] is not None]
        predictions.extend(p)
        folds.append(dict(train_n=len(train),first=min(r["date"] for r in ev),last=max(r["date"] for r in ev),
                          evaluation_n=len(ev),scored=len(p),coefficients=co,**compare(p)))
    selected=[r for r in predictions if r["score"]>.2]
    all_rows=[r for part in data.values() for r in part]
    return dict(cohort_n=len(rows),feature_available=sum(r["x"] is not None for r in all_rows),
      label_available=sum(r["gross_return_pct"] is not None for r in all_rows),
      usable=sum(r["x"] is not None and r["gross_return_pct"] is not None for r in all_rows),
      folds=folds,pooled=compare(predictions),selected=selected,rows=all_rows,predictions=predictions,
      selected_days=dict(Counter(r["date"] for r in selected)),no_trade_return_pct=0,
      holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)
