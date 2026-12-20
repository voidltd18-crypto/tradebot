"""Fixed-horizon historical price reconstruction and chronological research fit.

First eligible decision per symbol/UTC date must be selected before prices.
Pre-October only, July 17 through September 30 2026; no holdout access.
Indicative minute opens, not actual fills. No broker or production hooks.
"""
import json
import math
import sys
from collections import Counter
from datetime import timedelta, time as clock, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from .portfolio import time, number, Candidate, simulate
from .alpaca_history import SYMBOLS

START=time("2026-07-17T00:00:00Z")
SPLIT=time("2026-09-01T00:00:00Z")
END=time("2026-10-01T00:00:00Z")
NY=ZoneInfo("America/New_York")
COSTS=(0.1,0.2,0.5)
FEATURES=("intercept","confidence","quality","momentum","pullback","spread",
          "confidence_squared","momentum_squared","confidence_momentum","quality_momentum","momentum_spread")

def window(at):
    at=at.astimezone(timezone.utc)
    entry=at.replace(second=0,microsecond=0)+timedelta(minutes=1)
    exit=entry+timedelta(minutes=60)
    e,x=entry.astimezone(NY),exit.astimezone(NY)
    valid=(START<=at<END and exit<END and e.date()==x.date() and e.weekday()<5
           and clock(9,30)<=e.time() and x.time()<clock(16))
    return entry,exit,valid

def features(r):
    c,q,m,p,s=(float(number(r[k])) for k in ("confidence","quality","momentum","pullback","spread"))
    if not 0<=c<=1 or s<0: raise ValueError("Invalid scanner inputs")
    clip=lambda x:max(-3.,min(3.,x))
    c,q,m,p,s=map(clip,((c-.5)*2,q*20,m*50,p*10,s*100))
    return [1.,c,q,m,p,s,c*c,m*m,c*m,q*m,m*s]

def build(candidates,prices):
    # prices: id -> [entry_open, exit_open], nulls mean unavailable.
    seen=set(); days=set(); rows=[]
    for r in sorted(candidates,key=lambda r:(time(r["decision_at"]),int(r["decision_id"]))):
        i=str(r["decision_id"]); symbol=r["symbol"]; at=time(r["decision_at"]).astimezone(timezone.utc)
        key=(symbol,at.date())
        if i in seen or key in days or symbol not in SYMBOLS or not START<=at<END:
            raise ValueError("Duplicate, invalid universe, or holdout candidate")
        if r["original_decision"] not in ("APPROVED","REJECTED"):
            raise ValueError("Unexpected decision state")
        seen.add(i); days.add(key)
        entry,exit,eligible=window(at)
        pair=prices.get(i,[None,None])
        if len(pair)!=2: raise ValueError("Invalid price pair")
        a,b=(number(v) if v is not None else None for v in pair)
        if any(v is not None and v<=0 for v in (a,b)):
            raise ValueError("Nonpositive market price")
        part="TRAIN" if at<SPLIT else "VALIDATION"
        boundary=SPLIT if part=="TRAIN" else END
        status="outside_session" if not eligible else "crosses_split" if exit>=boundary else (
            "missing_entry" if a is None else "missing_exit" if b is None else "matched")
        y=float((b/a-1)*100) if status=="matched" else None
        rows.append(dict(decision_id=i,symbol=symbol,decision_at=at.isoformat(),
          entry_at=entry.isoformat(),exit_at=exit.isoformat(),split=part,status=status,
          original_decision=r["original_decision"],x=features(r),
          entry_open=str(a) if a is not None else None,exit_open=str(b) if b is not None else None,
          gross_return_pct=y))
    if set(prices)-seen: raise ValueError("Unrequested price pair")
    return rows

def solve_ridge(rows):
    data=[r for r in rows if r["split"]=="TRAIN" and r["status"]=="matched"]
    if len(data)<len(FEATURES)*5: raise ValueError("Insufficient training sample")
    n=len(FEATURES); reg=.05*len(data)
    a=[[sum(r["x"][i]*r["x"][j] for r in data)+(reg if i==j and i!=0 else 0.)
         for j in range(n)] for i in range(n)]
    b=[sum(r["x"][i]*max(-10.,min(10.,r["gross_return_pct"])) for r in data) for i in range(n)]
    for i in range(n):
        k=max(range(i,n),key=lambda k:abs(a[k][i]))
        a[i],a[k]=a[k],a[i]; b[i],b[k]=b[k],b[i]
        pivot=a[i][i]
        if abs(pivot)<1e-12: raise ValueError("Singular system")
        a[i]=[v/pivot for v in a[i]]; b[i]/=pivot
        for k in range(n):
            if k==i: continue
            factor=a[k][i]
            a[k]=[v-factor*w for v,w in zip(a[k],a[i])]; b[k]-=factor*b[i]
    if not all(map(math.isfinite,b)): raise ValueError("Nonfinite coefficients")
    return b

def score(row,coefficients):
    return sum(v*w for v,w in zip(row["x"],coefficients))

def evaluate(rows,coef,split):
    cohort=[r for r in rows if r["split"]==split and r["status"] not in ("outside_session","crosses_split")]
    cutoff=SPLIT if split=="TRAIN" else END
    rules={"all":lambda r:True,"original":lambda r:r["original_decision"]=="APPROVED",
           "ridge_fixed":lambda r:score(r,coef)>.2}
    out={}
    for rule,accepts in rules.items():
        chosen=[r for r in cohort if accepts(r)]
        known=[r for r in chosen if r["status"]=="matched"]
        vals=[r["gross_return_pct"] for r in known]
        sim=[Candidate(r["decision_id"],r["symbol"],time(r["entry_at"]),
              time(r["exit_at"]) if r["status"]=="matched" else None,
              Decimal(str(r["gross_return_pct"])) if r["status"]=="matched" else None) for r in chosen]
        out[rule]=dict(chosen=len(chosen),matched=len(known),unresolved=len(chosen)-len(known),
          gross_mean_pct=sum(vals)/len(vals) if vals else None,
          costs={str(c):dict(net_mean_pct=sum(v-c for v in vals)/len(vals) if vals else None,
               wins=sum(v>c for v in vals),portfolio=simulate(sim,cutoff,cost_pct=str(c))) for c in COSTS})
    return out

def run(candidates,prices):
    rows=build(candidates,prices)
    coef=solve_ridge(rows)
    return dict(features=FEATURES,coefficients=coef,methodology=dict(split_at=SPLIT.isoformat(),
      training_cutoff=END.isoformat(),entry="minute floor plus 1 minute open",hold_minutes=60,
      lambda_fraction=.05,threshold_pct=.2,fit_clip_pct=10,independent_provider=False,
      actual_fills=False,actual_costs=False,feature_lineage_verified=False,promotion_eligible=False),
      counts={s:dict(Counter(r["status"] for r in rows if r["split"]==s)) for s in ("TRAIN","VALIDATION")},
      metrics={s:evaluate(rows,coef,s) for s in ("TRAIN","VALIDATION")},rows=rows)

if __name__=="__main__":
    d=json.load(sys.stdin)
    print(json.dumps(run(d["candidates"],d["prices"]),allow_nan=False))
