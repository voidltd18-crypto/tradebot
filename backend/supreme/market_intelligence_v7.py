"""Quote-based, chronological development experiment. No I/O or order routes.
Frozen sample excludes V4/V6 quote-tested IDs. All parameters are research-only.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from hashlib import sha256
from math import isfinite
from statistics import mean, median
from .spaced_training import digest
from .broad_training import SHA
from .regime_v6 import dt, spread, path, metrics
from .regime_portfolio_v6 import portfolio, gate

FOLDS={"inner":("07","08"),"sep":("09",),"oct":("10",)}
SAMPLE_SHA="42cfc337c55f3bf6efe7863a0cc153732f77ed7fcad8c9b47ea2d66a6d49b87e"
COST_PROXY=.0031806551 # historical aggregate booked fee/turnover round-trip proxy; NOT specific fill costs
MODES=("fixed","short","delayed","dynamic")

def sample(cohort,used):
    if digest(cohort)!=SHA or len(cohort)!=1925 or len(used)!=93:raise ValueError("Invalid sample inputs")
    groups={}
    for k,months in FOLDS.items():
        days=defaultdict(list);seen=set()
        for r in sorted(cohort,key=lambda x:sha256(("supreme-v7:"+str(x["decision_id"])).encode()).hexdigest()):
            key=(r["decision_at"][:10],r["symbol"])
            if r["decision_at"][5:7] in months and str(r["decision_id"]) not in used and key not in seen:
                days[key[0]].append(r);seen.add(key)
        groups[k]=[r for j in range(max(map(len,days.values()))) for day in sorted(days) for r in days[day][j:j+1]][:40]
    if digest(groups)!=SAMPLE_SHA:raise ValueError("Frozen membership mismatch")
    return groups

def context(rows):
    """Market breadth proxy from prior distinct scanner stocks within 45 minutes.
    Local volatility/momentum classify the target independently of market breadth.
    Equal-time observations never affect each other; unknown stays unknown.
    """
    latest={};result={};simultaneous=defaultdict(list)
    for r in rows:simultaneous[dt(r["decision_at"])].append(r)
    for t,rs in sorted(simultaneous.items()):
        for r in rs:
            i=str(r["decision_id"])
            if i in result:raise ValueError("Duplicate decision")
            x=r.get("x");others=[v for s,(a,v) in latest.items() if s!=r["symbol"] and timedelta(0)<t-a<=timedelta(minutes=45)]
            b=median(others) if len(others)>=5 else None
            regime="unknown" if b is None else "rising" if b>=.1 else "falling" if b<=-.1 else "sideways"
            local="unknown" if x is None else "volatile" if x[3]>=.8 else "rising" if x[2]>=.1 else "falling" if x[2]<=-.1 else "sideways"
            result[i]=dict(regime=regime,local=local,breadth_n=len(others),breadth_median_pct=b)
        for r in sorted(rs,key=lambda x:int(x["decision_id"])):
            x=r.get("x")
            if x is not None:
                if not all(isfinite(v) for v in x):raise ValueError("Nonfinite feature")
                latest[r["symbol"]]=(t,x[2])
    return result

def skip(r,why):
    return dict(decision_id=str(r["decision_id"]),symbol=r["symbol"],decision_at=r["decision_at"],context=r["context"],
                admitted=False,reason=why,entry_offset=None,exit_offset=None,quote_return_pct=None)

def reference_path(r,quotes,mode):
    """Policies are scheduled, or explicitly delayed V6 checkpoint dynamic.
    At +1, all nonbaseline modes require tight spread; delayed path can reject
    at +5 using only then-observable quote. No chosen exit fallback.
    """
    if mode=="fixed":return path(r,quotes,"fixed")
    if mode=="dynamic":return path(r,quotes,"dynamic")
    if mode not in MODES:raise ValueError("Unknown policy")
    from decimal import Decimal as D
    i=str(r["decision_id"]);a=quotes[i+":1"];entry=5 if mode=="delayed" else 1
    if a["status"]!="valid":return skip(r,"missing_initial_quote")
    if spread(a)>D(".15"):return skip(r,"initial_spread")
    b=quotes[f"{i}:{entry}"]
    if b["status"]!="valid":return skip(r,"missing_entry_quote")
    if spread(b)>D(".15"):return skip(r,"entry_spread")
    if D(b["ask"])>D(a["ask"])*D("1.003"):return skip(r,"price_ceiling")
    end=31 if mode=="short" else 61;z=quotes[f"{i}:{end}"]
    gross=float(100*(D(z["bid"])/D(b["ask"])-1)) if z["status"]=="valid" else None
    return dict(decision_id=i,symbol=r["symbol"],decision_at=r["decision_at"],context=r["context"],admitted=True,
        reason=mode,entry_offset=entry,exit_offset=end,quote_return_pct=gross,entry_ask=b["ask"],exit_bid=z["bid"] if z["status"]=="valid" else None)

def report(paths):
    m=metrics(paths);vs=[r["quote_return_pct"] for r in paths if r["admitted"] and r["quote_return_pct"] is not None]
    m["estimated_fee_proxy_pct"]=COST_PROXY
    m["fee_proxy_mean_pct"]=mean(v-COST_PROXY for v in vs) if vs else None
    return m

def training_ok(m, minimum=15):
    stress=m["costs"]["0.5"]["mean_net_pct"]
    return m["n"]>=minimum and m["days"]>=5 and not m["unresolved"] and stress is not None and stress>0

def score_model(paths):
    """Shrink marginal regime, local and symbol means; not a fit to future rows."""
    valid=[p for p in paths if p["admitted"] and p["quote_return_pct"] is not None]
    base=mean(p["quote_return_pct"] for p in valid) if valid else None
    groups={}
    for dim in ("symbol","regime","local"):
        d=defaultdict(list)
        for p in valid:
            k=p["symbol"] if dim=="symbol" else p["context"][dim]
            d[k].append(p["quote_return_pct"])
        groups[dim]={k:dict(n=len(v),estimate=(sum(v)+10*base)/(len(v)+10)) for k,v in d.items()}
    return dict(base=base,groups=groups,eligible=training_ok(report(paths)))

def score(r,model):
    b=model["base"]
    if b is None:return None
    estimates=[]
    for dim in ("symbol","regime","local"):
        key=r["symbol"] if dim=="symbol" else r["context"][dim]
        v=model["groups"][dim].get(key)
        if v and v["n"]>=3 and key!="unknown":estimates.append(v["estimate"])
    return mean([b]+estimates)-.5

def rank(r,q,model,mode):
    s=score(r,model)
    if not model["eligible"] or r["context"]["regime"]=="unknown" or r["context"]["local"]=="unknown" or s is None or s<=0:
        return skip(r,"rank_abstain")|dict(expected_stress_net_pct=s)
    return reference_path(r,q,mode)|dict(expected_stress_net_pct=s)

def choose(train,q):
    """Predeclared policies assessed only on early training then on later
    chronological training. No fallback chosen from evaluation outcomes."""
    days=sorted({r["decision_at"][:10] for r in train});cut=days[len(days)//2]
    early=[r for r in train if r["decision_at"][:10]<cut]
    late=[r for r in train if r["decision_at"][:10]>=cut]
    if max(dt(r["decision_at"])+timedelta(minutes=61) for r in early)>=min(dt(r["decision_at"]) for r in late):raise ValueError("Inner overlap")
    diagnostics={}
    for mode in MODES:
        p=[reference_path(r,q,mode) for r in early];m=score_model(p)
        v=[rank(r,q,m,mode) for r in late]
        diagnostics[mode]=dict(early=report(p),later_ranked=report(v))
    candidates=[m for m in MODES if training_ok(diagnostics[m]["early"]) and training_ok(diagnostics[m]["later_ranked"],10)]
    mode=max(candidates,key=lambda m:diagnostics[m]["later_ranked"]["costs"]["0.5"]["mean_net_pct"]) if candidates else None
    model=score_model([reference_path(r,q,mode) for r in train]) if mode else None
    if model and not model["eligible"]:mode=None
    return mode,model,diagnostics

def evaluate(groups,q,contexts):
    if set(groups)!=set(FOLDS):raise ValueError("Invalid folds")
    all_ids=set();data={}
    for k,rs in groups.items():
        if len(rs)!=40:raise ValueError("Invalid sample count")
        data[k]=[]
        for r in rs:
            i=str(r["decision_id"])
            if i in all_ids or r["decision_at"][:4]!="2026" or r["decision_at"][5:7] not in FOLDS[k] or dt(r["decision_at"])<dt("2026-07-17T00:00:00Z"):raise ValueError("Invalid membership")
            all_ids.add(i);data[k].append(r|{"context":contexts[i]})
    if set(q)!={f"{i}:{o}" for i in all_ids for o in (1,5,16,31,61)}:raise ValueError("Incomplete quote grid")
    fs=[];ps={k:[] for k in (*MODES,"ranked")}
    for k,names in (("sep",("inner",)),("oct",("inner","sep"))):
        train=[r for n in names for r in data[n]]
        if max(dt(r["decision_at"])+timedelta(minutes=61) for r in train)>=min(dt(r["decision_at"]) for r in data[k]):raise ValueError("Fold overlap")
        mode,model,diag=choose(train,q)
        paths={m:[reference_path(r,q,m) for r in data[k]] for m in MODES}
        paths["ranked"]=[rank(r,q,model,mode) if mode else skip(r,"no_qualified_policy") for r in data[k]]
        for m,p in paths.items():ps[m]+=p
        fs.append(dict(name=k,train_n=len(train),evaluation_n=len(data[k]),selected_policy=mode,model=model,inner=diag,metrics={m:report(p) for m,p in paths.items()}))
    result=dict(folds=fs,pooled={m:report(p) for m,p in ps.items()},paths=ps,
        context_counts={k:dict(Counter(r["context"]["regime"] for r in rs)) for k,rs in data.items()},
        local_counts={k:dict(Counter(r["context"]["local"] for r in rs)) for k,rs in data.items()},
        portfolio={m:portfolio(p) for m,p in ps.items()},holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)
    result["gate"]=gate(result,"ranked")
    return result
