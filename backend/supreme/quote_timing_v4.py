"""Frozen development-only entry/exit timing, using SIP bid/ask references.

No orders, no production config, no holdout data. Quotes are as-of reference
prices, not proof of fills, live availability, or broker fee amounts.
"""
from collections import Counter
from datetime import timedelta
from statistics import mean
from .portfolio import time,number
from .spaced_training import digest,rederive_rows
from .expanded_training import END_V2
from .broad_training import blocks,MONTHS,UNIVERSE,predict,fit,admissible_training,select_robust
from .quote_reference import fetch
from zoneinfo import ZoneInfo
import time as wall

OUTER_SHA="daa89a8039d127efd5d3524d6cd9a9acf063ac5b317eefa61eda985cbfcf53b8"
OFFSETS=(1,5,16,31,61)
RULES=((1,61),(1,16),(1,31),(5,16),(5,31),(5,61))
COSTS=(0.,.1,.2,.5)
MAX_QUOTE_AGE=5
MAX_REQUESTS=600

def prepare(rows,old,new):
    orig,extra=blocks(rows)
    data={k:rederive_rows(orig[k],old[k],frozen=False,end=END_V2)+
       rederive_rows(extra[k],new[k],frozen=False,end=END_V2,universe=UNIVERSE) for k in MONTHS}
    train=admissible_training(data["jul_aug"])
    dates=sorted({r["date"] for r in train})
    cut=dates[len(dates)//2]
    early=[r for r in train if r["date"]<cut and time(r["decision_at"])+timedelta(minutes=61)<time(cut+"T00:00:00Z")]
    late=[r for r in data["jul_aug"] if r["date"]>=cut]
    inner,_=select_robust(predict(late,fit(early)),0,["high","low"])
    daily=set();weekly=Counter(); outer={}
    for k,names in (("sep",("jul_aug",)),("oct",("jul_aug","sep"))):
        t=admissible_training([r for name in names for r in data[name]])
        if max(time(r["decision_at"])+timedelta(minutes=61) for r in t)>=min(time(r["decision_at"]) for r in data[k]):
            raise ValueError("Overlapping fold")
        outer[k],_=select_robust(predict(data[k],fit(t)),0,["high","low"],daily=daily,weekly=weekly)
    ids=sorted([r["decision_id"] for v in outer.values() for r in v],key=int)
    if len(ids)!=66 or digest(ids)!=OUTER_SHA:raise ValueError("Frozen cap membership mismatch")
    return {"inner":inner,**outer}

def targets(rows):
    seen=set(); result={}
    for r in rows:
        i=str(r["decision_id"]); t=time(r["decision_at"]); f=t.replace(second=0,microsecond=0)
        if i in seen or r["symbol"] not in UNIVERSE or not time("2026-07-17T00:00:00Z")<=t<END_V2:
            raise ValueError("Duplicate or outside development cohort")
        seen.add(i)
        for offset in OFFSETS:
            at=f+timedelta(minutes=offset)
            ny=at.astimezone(ZoneInfo("America/New_York"))
            if at>=END_V2 or ny.weekday()>=5 or not 570<=ny.hour*60+ny.minute<960:raise ValueError("Outside regular session")
            result[(i,offset)]=(r["symbol"],at)
    if len(result)>MAX_REQUESTS:raise ValueError("Quote budget exceeded")
    return result

def parse(reply,symbol,at):
    if not isinstance(reply.get("quotes"),dict) or set(reply["quotes"])-{symbol}:raise ValueError("Unexpected quote response")
    q=reply["quotes"].get(symbol,[])
    if len(q)>1:raise ValueError("Unexpected quote count")
    if not q:return {"status":"missing"}
    q=q[0];qt=time(q["t"])
    age=(at-qt).total_seconds()
    if not 0<=age<=MAX_QUOTE_AGE:raise ValueError("Out-of-window quote")
    b,a,bs,asz=(number(q[k]) for k in ("bp","ap","bs","as"))
    return dict(status="valid" if 0<b<=a and bs>0 and asz>0 else "invalid",
        quote_at=q["t"],bid=str(b),ask=str(a),bid_size=str(bs),ask_size=str(asz),age_seconds=age)

def fetch_quotes(rows,get=fetch,sleep=wall.sleep,progress=None):
    plan=targets(rows); out={}
    for n,((i,offset),(sym,at)) in enumerate(sorted(plan.items(),key=lambda v:(v[1][1],v[1][0])),1):
        reply=get(dict(symbols=sym,start=(at-timedelta(seconds=MAX_QUOTE_AGE)).isoformat(),
            end=at.isoformat(),limit=1,sort="desc",feed="sip",asof="-"))
        out[f"{i}:{offset}"]=parse(reply,sym,at)
        if progress and n%25==0:progress(n,len(plan))
        sleep(.35)
    return dict(quotes=out,request_count=len(plan),evidence_sha256=digest(out))

def returns(rows,evidence,rule):
    result=[]
    for r in rows:
        i=str(r["decision_id"])
        a=evidence.get(f"{i}:{rule[0]}");b=evidence.get(f"{i}:{rule[1]}")
        gross=None
        if a and b and a["status"]==b["status"]=="valid":
            gross=float((number(b["bid"])/number(a["ask"])-1)*100)
        result.append(r|{"quote_return_pct":gross})
    return result

def summary(rows):
    v=[r["quote_return_pct"] for r in rows if r["quote_return_pct"] is not None]
    return dict(selected=len(rows),n=len(v),unresolved=len(rows)-len(v),
        gross_mean_pct=mean(v) if v else None,
        costs={str(c):dict(mean_net_pct=mean(x-c for x in v) if v else None,wins=sum(x>c for x in v)) for c in COSTS})

def rule_key(rule):return f"{rule[0]}_{rule[1]}"

def choose(train,evidence):
    # Complete-case intersection is training-only, never used to remove outer selections.
    common=[r for r in train if all(evidence.get(f'{r["decision_id"]}:{o}',{}).get("status")=="valid" for o in OFFSETS)]
    reports={rule_key(r):summary(returns(common,evidence,r)) for r in RULES}
    if len(common)<15 or len(common)<.8*len(train):return RULES[0],reports,"insufficient_paired_training"
    best=max(RULES,key=lambda r:reports[rule_key(r)]["costs"]["0.5"]["mean_net_pct"])
    if reports[rule_key(best)]["costs"]["0.5"]["mean_net_pct"]<=0:return RULES[0],reports,"no_positive_stressed_training_rule"
    return best,reports,"training_selected"

def evaluate(groups,evidence):
    rows=[r for g in groups.values() for r in g]
    plan=targets(rows);q=evidence["quotes"]
    if set(q)!={f"{i}:{o}" for i,o in plan} or digest(q)!=evidence["evidence_sha256"]:raise ValueError("Incomplete quote evidence")
    for (i,o),(sym,at) in plan.items():
        v=q[f"{i}:{o}"]
        if v["status"]=="missing":continue
        bp,ap,bs,asz=(number(v[k]) for k in ("bid","ask","bid_size","ask_size"))
        age=(at-time(v["quote_at"])).total_seconds()
        status="valid" if 0<bp<=ap and bs>0 and asz>0 else "invalid"
        if not 0<=age<=MAX_QUOTE_AGE or status!=v["status"] or age!=v["age_seconds"]:raise ValueError("Invalid saved quote")
    chosen=[];baseline=[];folds=[]
    for key,train_names in (("sep",("inner",)),("oct",("inner","sep"))):
        train=[r for n in train_names for r in groups[n]]
        ev=groups[key]
        if max(time(r["decision_at"])+timedelta(minutes=61) for r in train)>=min(time(r["decision_at"]) for r in ev):raise ValueError("Timing fold overlap")
        rule,reports,reason=choose(train,q)
        selected=returns(ev,q,rule);base=returns(ev,q,RULES[0])
        chosen+=selected;baseline+=base
        folds.append(dict(name=key,train_n=len(train),rule=rule_key(rule),reason=reason,training=reports,
            chosen=summary(selected),baseline=summary(base),
            diagnostics={rule_key(r):summary(returns(ev,q,r)) for r in RULES}))
    return dict(folds=folds,chosen=summary(chosen),baseline=summary(baseline),selected=chosen,
                baseline_rows=baseline,requests=evidence["request_count"],quote_status=dict(Counter(v["status"] for v in q.values())),
                timing_evidence_sha256=evidence["evidence_sha256"],source="historical_SIP_asof_bid_ask",
                actual_fills=False,actual_costs=False,holdout_accessed=False,promotion_eligible=False)
