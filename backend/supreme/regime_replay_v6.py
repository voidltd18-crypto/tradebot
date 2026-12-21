"""Verify compact Render export against frozen hashes then replay locally.
The compact references retain exact bid/ask strings but not quote timestamps/sizes;
the full source was checked on Render before extraction.
"""
import hashlib,json,sys
from pathlib import Path
from collections import Counter
from statistics import median
from .spaced_training import digest
from .broad_training import SHA
from .quote_timing_v4 import OUTER_SHA,OFFSETS
from .regime_v6 import evaluate,spread
from .regime_portfolio_v6 import portfolio,gate
HASHES={
 "inner":"07ef92400902a6e6f1da6cd8d9b9389598f2c532dc7012cb6b5fb2f32e226971",
 "sep":"492675822d0beb045be7466e2e9f42ee2d36153b5332012b0430de9ac8caea57",
 "oct":"2d0924002995115439b6d47aab9b778957ca0dba2e7705e2241b24af0a130d4c"}
REGIMES=dict(R="rising",F="falling",S="sideways",U="unknown")

def replay(cohort,compact):
    if len(cohort)!=1925 or digest(cohort)!=SHA:raise ValueError("Cohort mismatch")
    c={str(r["decision_id"]):r for r in cohort};groups={};context={};quotes={}
    for k,n in (("inner",27),("sep",42),("oct",24)):
        s=compact[k]
        if hashlib.sha256(s.encode()).hexdigest()!=HASHES[k]:raise ValueError("Compact evidence digest mismatch")
        groups[k]=[]
        for line in s.split(";"):
            i,reg,count,*pairs=line.split(",")
            if i in context or len(pairs)!=5 or len(groups[k])>=n:raise ValueError("Invalid compact row")
            r=c[i];month=r["decision_at"][5:7]
            if month not in {"inner":("07","08"),"sep":("09",),"oct":("10",)}[k]:raise ValueError("Invalid fold")
            groups[k].append(r);context[i]=dict(regime=REGIMES[reg],breadth_n=int(count))
            if (reg=="U")!=(int(count)<5):raise ValueError("Invalid regime coverage")
            for o,v in zip(OFFSETS,pairs):
                if v=="-":q=dict(status="missing")
                else:
                    b,a=v.split("/");q=dict(status="valid",bid=b,ask=a);spread(q)
                quotes[f"{i}:{o}"]=q
        if len(groups[k])!=n:raise ValueError("Invalid fold size")
    ids=sorted([str(r["decision_id"]) for k in ("sep","oct") for r in groups[k]],key=int)
    if digest(ids)!=OUTER_SHA:raise ValueError("Outer selection mismatch")
    if Counter(q["status"] for q in quotes.values())!=Counter(valid=452,missing=13):raise ValueError("Quote coverage mismatch")
    out=evaluate(groups,quotes,context)
    # Descriptive liquidity diagnostics; no optimization on evaluation results.
    out["liquidity"]={}
    for k,rs in groups.items():
        out["liquidity"][k]={}
        for o in (1,5):
            refs=[quotes[f"{r['decision_id']}:{o}"] for r in rs]
            spreads=[float(spread(q)) for q in refs if q["status"]=="valid"]
            out["liquidity"][k][str(o)]=dict(valid=len(spreads),missing=len(refs)-len(spreads),
                median_spread_pct=median(spreads) if spreads else None,
                above_015_pct=sum(x>.15 for x in spreads),
                size_and_depth_not_retained=True)
    out["portfolio"]={k:portfolio(v) for k,v in out["paths"].items()}
    out["gates"]={k:gate(out,k) for k in ("dynamic","ranked")}
    out["evidence"]=dict(cohort_sha256=SHA,outer_ids_sha256=OUTER_SHA,compact_sha256=HASHES,quote_count=len(quotes),
                         source_quote_sha256="8d50bfcfa2675fcd0669a48e50f7b5d4e0c303c90530387e7c9374830693b3ac",
                         compact_retains_bid_ask_only=True,raw_quote_verified_on_render=True)
    return out

if __name__=="__main__":
    p=Path(sys.argv[1]);c=json.loads((p/"broad_cohort.json").read_text())
    compact={k:(p/f"v6_compact_{k}.txt").read_text() for k in HASHES}
    print(json.dumps(replay(c,compact),allow_nan=False))
