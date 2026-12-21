"""Training-only, lagged historical market features and walk-forward challenger.

Raw historical bars may be revised; event-time alignment is not proof of
real-time availability. No scanner-derived inputs, trading hooks, or holdout.
"""
from datetime import timedelta,timezone
from collections import defaultdict
from statistics import mean
import json, math, sys
from .portfolio import time, number
from .alpaca_history import SYMBOLS

START=time("2026-07-17T00:00:00Z")
END=time("2026-09-01T00:00:00Z")
NAMES=("intercept","return_5m_pp","return_14m_pp","range_pp","range_position")
COSTS=(.1,.2,.5)

def floor_at(row, *, end=END, universe=SYMBOLS):
    t=time(row["decision_at"]).astimezone(timezone.utc)
    if not START<=t<end or row["symbol"] not in universe: raise ValueError("Outside training cohort")
    return t.replace(second=0,microsecond=0)

def summarize(row,bars, *, end=END, universe=SYMBOLS):
    """Exact 15-minute window ending at floor-2; last close >=1 minute old."""
    floor=floor_at(row,end=end,universe=universe); first=floor-timedelta(minutes=16); last=floor-timedelta(minutes=2)
    found={}
    for b in bars:
        t=time(b["t"])
        if not first<=t<=last or t.second or t.microsecond or t in found:
            raise ValueError("Future, duplicate or outside feature window")
        o,h,l,c,v=(number(b[k]) for k in ("o","h","l","c","v"))
        if l<=0 or l>min(o,c) or h<max(o,c) or v<0: raise ValueError("Invalid bar")
        found[t]=(h,l,c)
    def close(offset):
        b=found.get(floor-timedelta(minutes=offset))
        return str(b[2]) if b else None
    return [len(found),close(2),close(7),close(16),
            str(max(b[0] for b in found.values())) if found else None,
            str(min(b[1] for b in found.values())) if found else None]

def vector(summary):
    n,c2,c7,c16,hi,lo=summary
    if not isinstance(n,int) or not 0<=n<=15: raise ValueError("Invalid bar count")
    if n<10 or any(x is None for x in summary[1:]):return None
    c2,c7,c16,hi,lo=(float(number(x)) for x in summary[1:])
    if not 0<lo<=min(c2,c7,c16)<=max(c2,c7,c16)<=hi:raise ValueError("Invalid prices")
    clip=lambda x:max(-3.,min(3.,x))
    return [1.,clip(100*(c2/c7-1)),clip(100*(c2/c16-1)),clip(100*(hi/lo-1)),
            2*(c2-lo)/(hi-lo)-1 if hi>lo else 0.]

def fit(rows):
    n=len(NAMES)
    if len(rows)<25:raise ValueError("Insufficient fit samples")
    reg=.10*len(rows)
    a=[[sum(r["x"][i]*r["x"][j] for r in rows)+(reg if i==j and i else 0.) for j in range(n)] for i in range(n)]
    b=[sum(r["x"][i]*max(-10.,min(10.,r["gross_return_pct"])) for r in rows) for i in range(n)]
    for i in range(n):
        k=max(range(i,n),key=lambda k:abs(a[k][i]));a[i],a[k]=a[k],a[i];b[i],b[k]=b[k],b[i]
        p=a[i][i]
        if abs(p)<1e-12:raise ValueError("Singular system")
        a[i]=[v/p for v in a[i]];b[i]/=p
        for k in range(n):
            if k==i:continue
            f=a[k][i];a[k]=[v-f*w for v,w in zip(a[k],a[i])];b[k]-=f*b[i]
    if not all(math.isfinite(x) for x in b):raise ValueError("Nonfinite fit")
    return b

def stats(rows):
    vals=[r["gross_return_pct"] for r in rows]
    return dict(n=len(vals),gross_mean_pct=mean(vals) if vals else None,
                costs={str(c):dict(mean_net_pct=mean(v-c for v in vals) if vals else None,
                wins=sum(v>c for v in vals)) for c in COSTS})

def run(rows,summaries):
    result=[];seen=set()
    for r in sorted(rows,key=lambda r:(time(r["decision_at"]),int(r["decision_id"]))):
        floor=floor_at(r);i=str(r["decision_id"])
        if i in seen or r["split"]!="TRAIN":raise ValueError("Duplicate or nontraining row")
        seen.add(i);s=summaries.get(i,[0,None,None,None,None,None]);x=vector(s)
        # Require label known before cutoff and independent target arithmetic.
        e=time(r["entry_at"]);z=time(r["exit_at"])
        if r["status"]!="matched" or not (floor<e<z<END) or e!=floor+timedelta(minutes=1) or z-e!=timedelta(minutes=60):
            raise ValueError("Invalid fixed-window label chronology")
        a,b=number(r["entry_open"]),number(r["exit_open"]);y=float((b/a-1)*100)
        if a<=0 or b<=0 or abs(y-float(number(r["gross_return_pct"])))>1e-8:raise ValueError("Invalid label arithmetic")
        result.append(dict(decision_id=i,symbol=r["symbol"],decision_at=r["decision_at"],
          feature_window_start=(floor-timedelta(minutes=16)).isoformat(),feature_window_end=(floor-timedelta(minutes=2)).isoformat(),
          summary=s,x=x,gross_return_pct=y,date=floor.date().isoformat()))
    if set(summaries)-seen:raise ValueError("Unexpected summary")
    dates=sorted({r["date"] for r in result})
    if len(dates)!=22:raise ValueError("Unexpected frozen cohort dates")
    folds=[];predictions=[]
    for a,b in ((10,16),(16,22)):
        train=[r for r in result if r["date"] in dates[:a] and r["x"] is not None]
        eligible=[r for r in result if r["date"] in dates[a:b]]
        valid=[r for r in eligible if r["x"] is not None]
        if len(train)<25:
            folds.append(dict(train_n=len(train),evaluation_n=len(eligible),available=len(valid),status="insufficient_fit"));continue
        co=fit(train)
        scored=[r|{"score":sum(v*w for v,w in zip(r["x"],co))} for r in valid]
        selected=[r for r in scored if r["score"]>.2]
        predictions.extend(scored)
        folds.append(dict(train_n=len(train),train_last=dates[a-1],evaluation_first=dates[a],evaluation_last=dates[b-1],
           evaluation_n=len(eligible),available=len(valid),coefficients=co,all_available=stats(valid),challenger=stats(selected)))
    selected=[r for r in predictions if r["score"]>.2]
    return dict(feature_names=NAMES,cohort_n=len(result),available=sum(r["x"] is not None for r in result),folds=folds,
                pooled=dict(all_available=stats(predictions),challenger=stats(selected),no_trade_return_pct=0.),
                rows=result,predictions=predictions,actual_fills=False,actual_costs=False,independent_provider=False,
                feature_event_time_aligned=True,live_availability_verified=False,holdout_accessed=False,promotion_eligible=False)

if __name__=="__main__":
    d=json.load(sys.stdin);print(json.dumps(run(d["rows"],d["summaries"]),allow_nan=False))
