"""Bounded same-provider historical re-fetch. Standard library, read-only HTTP.

Run in a shell already containing APCA_API_KEY_ID and APCA_API_SECRET_KEY.
Never import the bot or call trading endpoints. Writes only a fresh private
temporary directory. No automatic upgrade, fallback, deploy, or retries.
"""
import argparse
import csv
import hashlib
import json
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

SYMBOLS=("GOOG","KO","MSFT","INTC","F","MARA","SAIL","CMG","NFLX","PPL")
START="2026-10-01T00:00:00Z"
END="2026-10-31T23:59:59Z"
URL="https://data.alpaca.markets/v2/stocks/bars"
MAX_PAGES=30
MAX_BYTES=8*1024*1024
MAX_ROWS=300000

def _utc(t):
    d=datetime.fromisoformat(t.replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("Naive timestamp")
    return d.astimezone(timezone.utc)

def _number(n):
    d=Decimal(str(n))
    if not d.is_finite(): raise ValueError("Nonfinite bar")
    return d

def validate(symbol,row):
    t=_utc(row["t"])
    if symbol not in SYMBOLS or not _utc(START)<=t<=_utc(END) or t.second or t.microsecond:
        raise ValueError("Unexpected symbol or timestamp")
    o,h,l,c=(_number(row[k]) for k in ("o","h","l","c"))
    v=_number(row["v"])
    if l<=0 or l>min(o,c) or h<max(o,c) or v<0:
        raise ValueError("Invalid OHLCV")
    return (symbol,t.isoformat(),str(o),str(h),str(l),str(c),str(v))

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def fetch_page(params):
    key=os.environ.get("APCA_API_KEY_ID")
    secret=os.environ.get("APCA_API_SECRET_KEY")
    if not key or not secret:
        raise RuntimeError("Existing Alpaca credentials not present in shell")
    request=urllib.request.Request(URL+"?"+urllib.parse.urlencode(params),
        headers={"APCA-API-KEY-ID":key,"APCA-API-SECRET-KEY":secret,"Accept":"application/json"},method="GET")
    try:
        with urllib.request.build_opener(NoRedirect).open(request,timeout=15) as response:
            raw=response.read(MAX_BYTES+1)
    except urllib.error.HTTPError as e:
        raise RuntimeError("Alpaca historical data returned HTTP "+str(e.code)) from None
    if len(raw)>MAX_BYTES:raise RuntimeError("Page byte budget exceeded")
    return json.loads(raw)

def export(feed,fetch=fetch_page,sleep=time.sleep):
    if feed not in ("sip","iex"):raise ValueError("Explicit SIP or IEX required")
    directory=Path(tempfile.mkdtemp(prefix="supreme-market-"))
    path=directory/"bars.csv"
    counts={s:0 for s in SYMBOLS}
    last={}
    tokens=set()
    params=dict(symbols=",".join(SYMBOLS),timeframe="1Min",start=START,end=END,
                feed=feed,adjustment="raw",limit=10000,sort="asc",asof="-")
    total=0
    with path.open("w",newline="") as f:
        os.chmod(path,0o600)
        writer=csv.writer(f)
        writer.writerow(("symbol","bar_at","open","high","low","close","volume"))
        for page in range(MAX_PAGES):
            data=fetch(dict(params))
            if not isinstance(data.get("bars"),dict):
                raise ValueError("Missing bars response")
            for symbol,rows in data["bars"].items():
                for row in rows:
                    r=validate(symbol,row)
                    if symbol in last and r[1]<=last[symbol]:
                        raise ValueError("Duplicate or unordered timestamp")
                    last[symbol]=r[1]
                    total+=1
                    if total>MAX_ROWS:raise RuntimeError("Row budget exceeded")
                    writer.writerow(r)
                    counts[symbol]+=1
            token=data.get("next_page_token")
            if not token:break
            if token in tokens:raise RuntimeError("Repeated page token")
            tokens.add(token)
            params["page_token"]=token
            sleep(2)
        else:
            raise RuntimeError("Page budget exhausted; incomplete export")
    if any(n==0 for n in counts.values()):raise RuntimeError("Incomplete symbol coverage")
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    manifest=dict(source="alpaca_historical_refetch",feed=feed,adjustment="raw",
        start=START,end=END,symbols=counts,rows=total,pages=page+1,sha256=sha,
        complete_pagination=True,independent_provider=False,promotion_eligible=False,
        retrieved_at=datetime.now(timezone.utc).isoformat(),csv=str(path))
    (directory/"manifest.json").write_text(json.dumps(manifest),encoding="utf-8")
    return manifest

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--feed",choices=("sip","iex"),required=True)
    try:
        print(json.dumps(export(p.parse_args().feed)))
    except Exception as e:
        # Never serialize HTTP response bodies, headers, request URLs, or secrets.
        print("Export failed:",type(e).__name__,str(e) if isinstance(e,RuntimeError) else "invalid data or connectivity")
        raise SystemExit(1)
