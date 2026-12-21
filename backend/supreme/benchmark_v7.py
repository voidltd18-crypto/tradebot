"""Strictly historical SPY/QQQ context; no trading endpoints."""
from collections import defaultdict
from decimal import Decimal
from datetime import timedelta
from statistics import median
from .alpaca_history import fetch_page
from .portfolio import time, number
from .spaced_training import digest
from .market_intelligence_v7 import SAMPLE_SHA
import time as wall

SYMS=("SPY","QQQ")
def summarize(raw):
    if set(raw)!=set(SYMS) or any(len(v)!=15 for v in raw.values()):raise ValueError("Invalid benchmark window")
    if any(b is None for v in raw.values() for b in v):return None
    out=[]
    for s in SYMS:
        v=[[number(n) for n in b] for b in raw[s]]
        if any(not 0<l<=c<=h for c,h,l in v):raise ValueError("Invalid benchmark bar")
        out.append([str(v[0][0]),str(v[-1][0]),str(max(b[1] for b in v)),str(min(b[2] for b in v))])
    return out

def classify(summary):
    if summary is None:return "unknown"
    if len(summary)!=2:raise ValueError("Invalid benchmark summary")
    vals=[[number(x) for x in v] for v in summary]
    if any(not 0<l<=min(a,b)<=max(a,b)<=h for a,b,h,l in vals):raise ValueError("Invalid benchmark range")
    m=median([100*(b/a-1) for a,b,h,l in vals]);rg=median([100*(h/l-1) for a,b,h,l in vals])
    return "volatile" if rg>=Decimal(".4") else "rising" if m>=Decimal(".1") else "falling" if m<=Decimal("-.1") else "sideways"

def fetch_benchmarks(groups,get=fetch_page,sleep=wall.sleep):
    if digest(groups)!=SAMPLE_SHA:raise ValueError("Frozen sample required")
    days=defaultdict(list);raw={}
    for rs in groups.values():
        for r in rs:days[r["decision_at"][:10]].append(r)
    if len(days)>80:raise ValueError("Request budget")
    for day,rs in sorted(days.items()):
        floors={str(r["decision_id"]):time(r["decision_at"]).replace(second=0,microsecond=0) for r in rs}
        start=min(floors.values())-timedelta(minutes=16);end=max(floors.values())-timedelta(minutes=2)
        if start<time("2026-07-17T00:00:00Z") or end>=time("2026-11-01T00:00:00Z"):raise ValueError("Outside development")
        data=get(dict(symbols="SPY,QQQ",timeframe="1Min",start=start.isoformat(),end=end.isoformat(),feed="sip",
                      adjustment="raw",limit=10000,sort="asc",asof="-"))
        if data.get("next_page_token") or set(data["bars"])-set(SYMS):raise ValueError("Unexpected page")
        bars={}
        for s,rs in data["bars"].items():
            for b in rs:
                t=time(b["t"])
                if not start<=t<=end or t.second or t.microsecond or (s,t) in bars:raise ValueError("Invalid benchmark time")
                o,h,l,c,v=(number(b[x]) for x in ("o","h","l","c","v"))
                if not 0<l<=min(o,c)<=max(o,c)<=h or v<0:raise ValueError("Invalid benchmark OHLCV")
                bars[s,t]=[str(c),str(h),str(l)]
        for i,f in floors.items():
            raw[i]={s:[bars.get((s,f-timedelta(minutes=k))) for k in range(16,1,-1)] for s in SYMS}
        sleep(.5)
    return dict(raw=raw,raw_sha256=digest(raw),requests=len(days),context={i:classify(summarize(v)) for i,v in raw.items()})
