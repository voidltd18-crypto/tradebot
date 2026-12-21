"""Offline entry-time quote availability/spread filter; never filter on exit."""
from collections import Counter
from decimal import Decimal
from .portfolio import number, time
from .quote_timing_v4 import returns, summary, targets, MAX_QUOTE_AGE
from .spaced_training import digest

LIMIT_PCT=Decimal(".10")
def screen(groups,evidence):
    plan=targets([r for v in groups.values() for r in v])
    q=evidence["quotes"]
    if set(q)!={f"{i}:{o}" for i,o in plan} or digest(q)!=evidence["evidence_sha256"]:
        raise ValueError("Evidence mismatch")
    for (i,o),(_,at) in plan.items():
        v=q[f"{i}:{o}"]
        if v["status"]=="missing":continue
        b,a,bs,asz=(number(v[k]) for k in ("bid","ask","bid_size","ask_size"))
        age=(at-time(v["quote_at"])).total_seconds()
        expected="valid" if 0<b<=a and bs>0 and asz>0 else "invalid"
        if not 0<=age<=MAX_QUOTE_AGE or v["status"]!=expected:
            raise ValueError("Invalid saved quote")
    picked={};counts={}
    for k,rows in groups.items():
        picked[k]=[]; counts[k]=Counter()
        for r in rows:
            i=str(r["decision_id"]);a=q[f"{i}:1"]
            if a["status"]!="valid":
                counts[k]["unavailable_entry"]+=1;continue
            bid,ask=number(a["bid"]),number(a["ask"])
            age=(plan[(i,1)][1]-time(a["quote_at"])).total_seconds()
            if not 0<bid<=ask or not 0<=age<=MAX_QUOTE_AGE or number(a["bid_size"])<=0 or number(a["ask_size"])<=0:
                raise ValueError("Invalid entry quote")
            if 200*(ask-bid)/(ask+bid)>LIMIT_PCT:
                counts[k]["wide"]+=1;continue
            counts[k]["pass"]+=1;picked[k].append(r)
    result={k:returns(v,q,(1,61)) for k,v in picked.items()}
    return dict(folds={k:summary(v) for k,v in result.items()},counts={k:dict(v) for k,v in counts.items()},
                chosen=summary(result["sep"]+result["oct"]),selected=result["sep"]+result["oct"],
                actual_fills=False,actual_costs=False,promotion_eligible=False)
