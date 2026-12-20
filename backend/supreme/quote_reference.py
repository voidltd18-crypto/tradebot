"""Bounded, read-only historical SIP quote lookup for an October evidence audit.

Use existing Alpaca credentials only. No order endpoints; never print secrets.
Latest quote on or before decision, limited to a 60-second window.
This is not a reconstruction of the scanner's actual consumed quote.
"""
import json
import os
import sys
import time as wall
import urllib.parse
import urllib.request
import urllib.error
from datetime import timedelta
from decimal import Decimal
from .portfolio import time, number
from .alpaca_history import NoRedirect, SYMBOLS

START, END = time("2026-10-01T00:00:00Z"), time("2026-11-01T00:00:00Z")
URL = "https://data.alpaca.markets/v2/stocks/quotes"
MAX_REQUESTS = 100
MAX_BYTES = 65536

def fetch(params):
    key, secret = os.environ.get("APCA_API_KEY_ID"), os.environ.get("APCA_API_SECRET_KEY")
    if not key or not secret:
        raise RuntimeError("Existing Alpaca credentials unavailable")
    req = urllib.request.Request(URL+"?"+urllib.parse.urlencode(params),
        headers={"APCA-API-KEY-ID":key,"APCA-API-SECRET-KEY":secret,"Accept":"application/json"})
    try:
        with urllib.request.build_opener(NoRedirect).open(req,timeout=10) as res:
            payload=res.read(MAX_BYTES+1)
    except urllib.error.HTTPError as exc:
        raise RuntimeError("Historical quote request returned HTTP "+str(exc.code)) from None
    if len(payload)>MAX_BYTES:
        raise RuntimeError("Quote response exceeded byte budget")
    return json.loads(payload)

def audit(rows, get=fetch, sleep=wall.sleep):
    unique = {}
    for r in rows:
        symbol, at = r["symbol"],time(r["decision_at"])
        if symbol not in SYMBOLS or not START<=at<END:
            raise ValueError("Candidate outside authorised October universe")
        key=(symbol,at)
        unique.setdefault(key,[]).append(r)
    if len(unique)>MAX_REQUESTS:
        raise ValueError("Request budget exceeded")
    collected=[]
    for (symbol,at), candidates in sorted(unique.items()):
        start=at-timedelta(seconds=60)
        reply=get(dict(symbols=symbol,start=start.isoformat(),end=at.isoformat(),
                       limit=1,sort="desc",feed="sip",asof="-"))
        if not isinstance(reply.get("quotes"),dict):
            raise ValueError("Unexpected quote response")
        quotes=reply["quotes"].get(symbol,[])
        if len(quotes)>1:
            raise ValueError("Unexpected quote count")
        # The question is the *latest* quote, not complete pagination.
        # A nonempty next-page token only indicates earlier quotes exist.
        row=quotes[0] if quotes else None
        quote=None
        status="missing_quote"
        if row is not None:
            qt=time(row["t"])
            if not start<=qt<=at:
                raise ValueError("Quote outside requested as-of window")
            bid,ask=number(row["bp"]),number(row["ap"])
            bs,asize=number(row["bs"]),number(row["as"])
            quote=dict(quote_at=row["t"],bid=str(bid),ask=str(ask),
                       bid_size=str(bs),ask_size=str(asize),
                       age_seconds=(at-qt).total_seconds())
            status="valid" if 0<bid<=ask and bs>0 and asize>0 else "invalid_quote"
        for candidate in candidates:
            item=dict(rule=candidate["rule"],decision_id=str(candidate["decision_id"]),
                      symbol=symbol,decision_at=at.isoformat(),status=status,quote=quote)
            price=candidate.get("decision_price")
            if status=="valid" and price is not None and number(price)>0:
                p=number(price)
                item["scanner_vs_quote_mid_pct"]=float((p/((bid+ask)/2)-1)*100)
                item["scanner_below_bid"]=p<bid
                item["scanner_above_ask"]=p>ask
                item["spread_bps"]=float((ask-bid)/((bid+ask)/2)*10000)
            collected.append(item)
        sleep(.25)
    return dict(source="alpaca_historical_sip",independent_provider=False,
                actual_scanner_quote=False,actual_fills=False,request_count=len(unique),
                records=collected,promotion_eligible=False)

if __name__=="__main__":
    try:
        print(json.dumps(audit(json.load(sys.stdin)),allow_nan=False))
    except RuntimeError as exc:
        print(str(exc),file=sys.stderr)
        raise SystemExit(1)
    except Exception as exc:
        print("Quote audit failed:",type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
