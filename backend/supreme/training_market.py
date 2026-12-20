"""Bounded market-data fetch for the pre-October fixed-window cohort.

Uses existing Alpaca credentials only; returns exact requested open prices.
No database or trading endpoints, no automatic retries or subscriptions.
"""
import json
import sys
import time as wall
from collections import defaultdict
from datetime import timedelta
from .portfolio import time,number
from .training_labels import window,START,END
from .alpaca_history import SYMBOLS,fetch_page

def fetch_prices(candidates,fetch=fetch_page,sleep=wall.sleep):
    groups=defaultdict(list); pairs={}; keys=set()
    for r in candidates:
        i=str(r["decision_id"]); s=r["symbol"]; at=time(r["decision_at"])
        if i in pairs or s not in SYMBOLS or not START<=at<END: raise ValueError("Unexpected candidate")
        e,x,ok=window(at); pairs[i]=[None,None]
        if ok:
            groups[e.date()].append((i,s,e,x)); keys.update(((s,e),(s,x)))
    if len(groups)>55 or len(pairs)>1000: raise ValueError("Request scope exceeded")
    found={}; requests=0; scanned=0
    for day,items in sorted(groups.items()):
        start=min(r[2] for r in items); end=max(r[3] for r in items)
        symbols=sorted({r[1] for r in items})
        p=dict(symbols=",".join(symbols),timeframe="1Min",start=start.isoformat(),end=end.isoformat(),
               feed="sip",adjustment="raw",limit=10000,sort="asc",asof="-")
        tokens=set()
        while True:
            if requests>=100: raise RuntimeError("Page budget exhausted")
            data=fetch(dict(p)); requests+=1
            if not isinstance(data.get("bars"),dict): raise ValueError("Unexpected bar response")
            for s,bars in data["bars"].items():
                if s not in symbols: raise ValueError("Unexpected symbol")
                for b in bars:
                    scanned+=1
                    if scanned>500000: raise RuntimeError("Input row budget exceeded")
                    t=time(b["t"])
                    if not start<=t<=end or t.second or t.microsecond: raise ValueError("Unexpected timestamp")
                    k=(s,t)
                    if k not in keys: continue
                    if k in found: raise ValueError("Duplicate requested bar")
                    o,h,l,c,v=(number(b[k]) for k in ("o","h","l","c","v"))
                    if l<=0 or l>min(o,c) or h<max(o,c) or v<0: raise ValueError("Invalid bar")
                    found[k]=str(o)
            token=data.get("next_page_token")
            sleep(.5)
            if not token: break
            if token in tokens: raise RuntimeError("Repeated page token")
            tokens.add(token);p["page_token"]=token
        for i,s,e,x in items: pairs[i]=[found.get((s,e)),found.get((s,x))]
    return dict(prices=pairs,manifest=dict(source="alpaca_sip_raw_1Min",requests=requests,
      input_bars=scanned,requested_points=len(keys),matched_points=len(found),complete_pagination=True,
      independent_provider=False,promotion_eligible=False))

if __name__=="__main__":
    try: print(json.dumps(fetch_prices(json.load(sys.stdin)),allow_nan=False))
    except Exception as e:
        print("Market fetch failed:",type(e).__name__,str(e) if isinstance(e,RuntimeError) else "",file=sys.stderr)
        raise SystemExit(1)
