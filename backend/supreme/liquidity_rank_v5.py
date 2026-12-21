"""Development-only ranker for frozen July–October market-bar evidence.
No market requests, execution, holdout access, or production integration.
"""
from collections import Counter
from datetime import timedelta
from math import isfinite, log1p, sqrt
from statistics import mean, pstdev
from .broad_training import blocks, MONTHS, UNIVERSE, select_robust, report
from .expanded_training import END_V2
from .spaced_training import rederive_rows, digest
from .market_features import fit
from .portfolio import time, number, Candidate, simulate
from .research_gate import assess

FEATURES=("r5","r14","range","position","log_dollar_volume","recent_volume_ratio",
          "realized_volatility","directional_efficiency","momentum_range_interaction")
THRESHOLDS=(.20,.35,.50)
def market_vector(row, raw):
    """All 15 complete bars must end at least one minute before decision."""
    f=time(row["decision_at"]).replace(second=0,microsecond=0)
    if row["x"] is None:return None
    bars=[raw.get((row["symbol"],f-timedelta(minutes=i))) for i in range(16,1,-1)]
    if any(b is None for b in bars):return None
    c=[float(number(b["c"])) for b in bars];v=[float(number(b["v"])) for b in bars]
    if min(c)<=0 or min(v)<0:raise ValueError("Invalid prices/volume")
    if sum(v[:10])<=0 or sum(v[10:])<=0:return None
    ret=[100*(b/a-1) for a,b in zip(c,c[1:])]
    _,r5,r14,ran,pos=row["x"]
    out=[r5,r14,ran,pos,log1p(mean(a*b for a,b in zip(c,v))),
         min(10,mean(v[10:])/mean(v[:10])),pstdev(ret),
         abs(sum(ret))/sum(abs(r) for r in ret) if any(ret) else 0.,r5*ran]
    if not all(isfinite(t) for t in out): raise ValueError("Nonfinite feature")
    return out

def derive(rows,old,new):
    orig,extra=blocks(rows); data={}
    for k in MONTHS:
        data[k]=[]
        for cohort,evidence,universe in ((orig[k],old[k],None),(extra[k],new[k],UNIVERSE)):
            args=dict(frozen=False,end=END_V2)
            if universe is not None:args["universe"]=universe
            rs=rederive_rows(cohort,evidence,**args)
            raw={(s,time(b["t"])):b for s,b in evidence["raw"]}
            for r in rs:data[k].append(r|{"z":market_vector(r,raw)})
    return data

def fit_ridge(train):
    if len(train)<25:raise ValueError("Insufficient training")
    d=len(FEATURES); mu=[mean(r["z"][i] for r in train) for i in range(d)]
    sd=[max(1e-8,pstdev(r["z"][i] for r in train)) for i in range(d)]
    def transform(z):return [1.]+[max(-5.,min(5.,(v-m)/s)) for v,m,s in zip(z,mu,sd)]
    x=[transform(r["z"]) for r in train]
    y=[max(-10.,min(10.,r["gross_return_pct"])) for r in train]
    n=d+1; reg=.15*len(x)
    a=[[sum(z[i]*z[j] for z in x)+(reg if i==j and i else 0.) for j in range(n)] for i in range(n)]
    b=[sum(z[i]*t for z,t in zip(x,y)) for i in range(n)]
    for i in range(n):
        k=max(range(i,n),key=lambda k:abs(a[k][i]));a[i],a[k]=a[k],a[i];b[i],b[k]=b[k],b[i]
        p=a[i][i]
        if abs(p)<1e-12:raise ValueError("Singular matrix")
        a[i]=[v/p for v in a[i]];b[i]/=p
        for k in range(n):
            if k==i:continue
            f=a[k][i];a[k]=[v-f*w for v,w in zip(a[k],a[i])];b[k]-=f*b[i]
    return dict(mu=mu,sd=sd,coef=b)

def score(row,model):
    return model["coef"][0]+sum(w*max(-5.,min(5.,(v-m)/s)) for w,v,m,s in
            zip(model["coef"][1:],row["z"],model["mu"],model["sd"]))

def causal_pick(rows, threshold, daily=None, weekly=None):
    if threshold is None:return []
    daily=set() if daily is None else daily
    weekly=Counter() if weekly is None else weekly
    picked=[]
    for r in sorted(rows,key=lambda r:(time(r["decision_at"]),int(r["decision_id"]))):
        if r["score"]<=threshold:continue
        day=(r["symbol"],r["date"]);iso=time(r["decision_at"]).isocalendar()
        week=(r["symbol"],iso.year,iso.week)
        if day in daily or weekly[week]>=2:continue
        daily.add(day);weekly[week]+=1;picked.append(r)
    return picked

def predictions(rows,model):
    return [r|{"score":score(r,model)} for r in rows if r["z"] is not None]

def usable(rows):
    return [r for r in rows if r["z"] is not None and r["gross_return_pct"] is not None]

def choose(train):
    dates=sorted({r["date"] for r in train})
    if len(dates)<8:return None,{}
    cut=dates[len(dates)//2]
    early=usable([r for r in train if r["date"]<cut and time(r["decision_at"])+timedelta(minutes=61)<time(cut+"T00:00:00Z")])
    late=[r for r in train if r["date"]>=cut]
    if len(early)<25:return None,{}
    pred=predictions(late,fit_ridge(early))
    reports={}
    for t in THRESHOLDS:
        p=causal_pick(pred,t); m=report(p)
        m["days"]=len({r["date"] for r in p})
        m["eligible"]=m["n"]>=15 and m["days"]>=5 and not m["unresolved"] and m["costs"]["0.5"]["mean_net_pct"]>0
        reports[str(t)]=m
    ok=[t for t in THRESHOLDS if reports[str(t)]["eligible"]]
    return (max(ok,key=lambda t:reports[str(t)]["costs"]["0.5"]["mean_net_pct"]) if ok else None),reports

def portfolio(rows):
    candidates=[]
    for r in rows:
        f=time(r["decision_at"]).replace(second=0,microsecond=0)
        y=r["gross_return_pct"]
        candidates.append(Candidate(str(r["decision_id"]),r["symbol"],f+timedelta(minutes=1),
                                    f+timedelta(minutes=61) if y is not None else None,
                                    number(y) if y is not None else None))
    return {str(c):simulate(candidates,END_V2,cost_pct=str(c)) for c in (.2,.5)}

def evaluate(data):
    folds=[];new=[];base=[];daily=set();weekly=Counter();bd=set();bw=Counter()
    ids=set()
    for k in MONTHS:
        for r in data[k]:
            t=time(r["decision_at"])
            if not time("2026-07-17T00:00:00Z")<=t<END_V2 or r["decision_id"] in ids:raise ValueError("Invalid development membership")
            ids.add(r["decision_id"])
    for train_names,k in ((("jul_aug",),"sep"),(("jul_aug","sep"),"oct")):
        train=[r for n in train_names for r in data[n]];ev=data[k]
        if max(time(r["decision_at"])+timedelta(minutes=61) for r in train)>=min(time(r["decision_at"]) for r in ev):raise ValueError("Fold overlap")
        threshold,inner=choose(train); model=fit_ridge(usable(train));pred=predictions(ev,model)
        p=causal_pick(pred,threshold,daily,weekly)
        oldtrain=[r for r in train if r["x"] is not None and r["gross_return_pct"] is not None]
        co=fit(oldtrain);oldpred=[r|{"score":sum(v*w for v,w in zip(r["x"],co))} for r in ev if r["x"] is not None]
        b,_=select_robust(oldpred,0,["high","low"],daily=bd,weekly=bw)
        new+=p;base+=b
        folds.append(dict(name=k,threshold=threshold,inner=inner,train_n=len(usable(train)),
                          evaluation_n=len(ev),scored=len(pred),model=model,challenger=report(p),baseline=report(b)))
    res=dict(cohort_n=len(ids),folds=folds,selected=new,baseline_selected=base,
             pooled=dict(challenger=report(new),baseline=report(base)),portfolio=dict(challenger=portfolio(new),baseline=portfolio(base)),
             features=FEATURES,holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)
    res["gate"]=assess(res)
    return res
