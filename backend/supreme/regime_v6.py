"""Research-only V6: causal breadth, quote entry/exit, and stress-aware scoring.
All numerical thresholds predeclared for development, not deployment.
"""
from collections import Counter
from datetime import datetime, timedelta
from statistics import mean, median
from decimal import Decimal
from math import isfinite

D=Decimal
COSTS=(0.,.2,.5)
def dt(s):
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.tzinfo is None:raise ValueError("Missing timezone")
    return t

def breadth_context(rows):
    """Latest OTHER-symbol observations strictly before target, <=15 min old.
    Not a benchmark index: sparse scanner-universe breadth only.
    """
    latest={}; out={}; ordered=sorted(rows,key=lambda r:(dt(r["decision_at"]),int(r["decision_id"])))
    for r in ordered:
        t=dt(r["decision_at"]);i=str(r["decision_id"]);s=r["symbol"]
        if i in out:raise ValueError("Duplicate decision")
        eligible=[v for k,(at,v) in latest.items() if k!=s and timedelta(0)<t-at<=timedelta(minutes=15)]
        b=median(eligible) if len(eligible)>=5 else None
        regime="unknown" if b is None else "rising" if b>=.1 else "falling" if b<=-.1 else "sideways"
        out[i]=dict(regime=regime,breadth_n=len(eligible),breadth_median_pct=b)
        x=r.get("x")
        if x is not None:
            v=float(x[2])
            if not isfinite(v):raise ValueError("Nonfinite breadth")
            latest[s]=(t,v)
    return out

def spread(q):
    a,b=D(q["ask"]),D(q["bid"])
    if not a.is_finite() or not b.is_finite() or not 0<b<=a:raise ValueError("Invalid quote")
    return 200*(a-b)/(a+b)

def path(r,quotes,mode="dynamic"):
    """Decision at +1, quote-reference entry +5 with pre-set price ceiling.
    Dynamic exit signal at +16; later reference execution at +31 or +61.
    Missing chosen exit stays unresolved; no future-price fallback.
    """
    i=str(r["decision_id"]);ctx=r["context"]
    if mode not in ("dynamic","fixed"):raise ValueError("Unknown path")
    def q(o):return quotes[f"{i}:{o}"]
    def valid(o):return q(o)["status"]=="valid"
    def skip(why):return dict(decision_id=i,symbol=r["symbol"],decision_at=r["decision_at"],context=ctx,
                              admitted=False,reason=why,entry_offset=None,exit_offset=None,quote_return_pct=None)
    if not valid(1):return skip("missing_initial_quote")
    start=1;end=61;why="fixed"
    if mode=="dynamic":
        if spread(q(1))>D(".15"):return skip("initial_spread")
        if not valid(5):return skip("missing_entry_quote")
        if spread(q(5))>D(".15"):return skip("entry_spread")
        if D(q(5)["ask"])>D(q(1)["ask"])*D("1.003"):return skip("price_ceiling")
        start=5;why="time_exit"
        if valid(16):
            mark=100*(D(q(16)["bid"])/D(q(5)["ask"])-1)
            if mark<=D("-.25") or mark>=D(".70"):
                end=31;why="checkpoint_loss" if mark<=D("-.25") else "checkpoint_profit"
        else:why="missing_checkpoint_time_exit"
    gross=float(100*(D(q(end)["bid"])/D(q(start)["ask"])-1)) if valid(end) else None
    return dict(decision_id=i,symbol=r["symbol"],decision_at=r["decision_at"],context=ctx,admitted=True,
                reason=why,entry_offset=start,exit_offset=end,quote_return_pct=gross,
                entry_ask=q(start)["ask"],exit_bid=q(end)["bid"] if valid(end) else None)

def metrics(rows):
    admitted=[r for r in rows if r["admitted"]]; vals=[r["quote_return_pct"] for r in admitted if r["quote_return_pct"] is not None]
    return dict(opportunities=len(rows),selected=len(admitted),n=len(vals),unresolved=len(admitted)-len(vals),
                skipped=dict(Counter(r["reason"] for r in rows if not r["admitted"])),
                exit_reasons=dict(Counter(r["reason"] for r in admitted)),
                days=len({r["decision_at"][:10] for r in admitted}),
                gross_mean_pct=mean(vals) if vals else None,
                costs={str(c):dict(mean_net_pct=mean(v-c for v in vals) if vals else None,wins=sum(v>c for v in vals)) for c in COSTS})

def train_rank(paths):
    """Earlier completed quote paths only; shrink regime means toward pooled.
    Abstain globally unless the earlier path passes stress and support tests.
    """
    m=metrics(paths);pool=m["gross_mean_pct"];ok=m["n"]>=15 and m["days"]>=5 and not m["unresolved"] and pool is not None and pool>.5
    regimes={}
    for name in ("rising","falling","sideways","unknown"):
        vs=[r["quote_return_pct"] for r in paths if r["admitted"] and r["context"]["regime"]==name and r["quote_return_pct"] is not None]
        n=len(vs);gross=(sum(vs)+5*pool)/(n+5) if pool is not None else None
        regimes[name]=dict(n=n,expected_gross_pct=gross,expected_stress_net_pct=gross-.5 if gross is not None else None,
                           allow=bool(ok and name!="unknown" and n>=5 and gross is not None and gross>.5))
    return dict(global_eligible=bool(ok),training=m,regimes=regimes)

def ranked(r,quotes,model):
    estimate=model["regimes"][r["context"]["regime"]]
    if not estimate["allow"]:
        return dict(decision_id=str(r["decision_id"]),symbol=r["symbol"],decision_at=r["decision_at"],context=r["context"],
                    admitted=False,reason="rank_abstain",entry_offset=None,exit_offset=None,quote_return_pct=None,expected_stress_net_pct=estimate["expected_stress_net_pct"])
    return path(r,quotes)|dict(expected_stress_net_pct=estimate["expected_stress_net_pct"])

def evaluate(groups,quotes,context):
    """Frozen quote cohort only; no labels from November or December."""
    if set(groups)!={"inner","sep","oct"}:raise ValueError("Unexpected folds")
    ids=set();data={}
    for k,rs in groups.items():
        data[k]=[]
        for r in rs:
            i=str(r["decision_id"]);t=dt(r["decision_at"])
            if i in ids or not dt("2026-07-17T00:00:00Z")<=t<dt("2026-11-01T00:00:00Z"):raise ValueError("Invalid membership")
            ids.add(i);data[k].append(r|{"context":context[i]})
    folds=[];all_paths={k:[] for k in ("fixed","dynamic","ranked")}
    for name,train_names in (("sep",("inner",)),("oct",("inner","sep"))):
        train=[r for k in train_names for r in data[k]];ev=data[name]
        if max(dt(r["decision_at"])+timedelta(minutes=61) for r in train)>=min(dt(r["decision_at"]) for r in ev):raise ValueError("Overlap")
        model=train_rank([path(r,quotes) for r in train])
        paths={"fixed":[path(r,quotes,"fixed") for r in ev],"dynamic":[path(r,quotes) for r in ev],"ranked":[ranked(r,quotes,model) for r in ev]}
        for k,v in paths.items():all_paths[k]+=v
        folds.append(dict(name=name,train_n=len(train),evaluation_n=len(ev),rank=model,metrics={k:metrics(v) for k,v in paths.items()}))
    return dict(folds=folds,pooled={k:metrics(v) for k,v in all_paths.items()},paths=all_paths,
                context_counts={k:dict(Counter(r["context"]["regime"] for r in rs)) for k,rs in data.items()},
                holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)
