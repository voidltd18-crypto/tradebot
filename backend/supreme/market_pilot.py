"""Independent October 2026 market-data pilot, offline only.

CSV inputs must be licensed, authenticated Databento EQUS.MINI exports,
with decimal prices, ISO UTC timestamps, and symbol mapping enabled.
BBO snapshots are not guaranteed fills or fresh quotes: provider BBO fields
may be carried forward, and the dataset covers component venues only.
No raw provider data belongs in Git. No orders, APIs or production writes.
"""
import csv
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from .portfolio import number, time

SYMBOLS = ("GOOG", "KO", "MSFT", "INTC", "F", "MARA", "SAIL", "CMG", "NFLX", "PPL")
START = datetime(2026,10,1,tzinfo=timezone.utc)
END = datetime(2026,11,1,tzinfo=timezone.utc)
MINUTE = timedelta(minutes=1)

def _minute(s):
    t = time(s).astimezone(timezone.utc)
    if t.second or t.microsecond:
        raise ValueError("Expected minute-boundary timestamp")
    return t

def _price(value):
    n = number(value)
    if not Decimal(0) < n < Decimal(1000000):
        raise ValueError("Invalid or unscaled price")
    return n

class PilotSeries:
    """Strictly parse a minute snapshot stream. Conflicting duplicates abort."""
    def __init__(self, rows, kind):
        if kind not in ("bbo-1m", "ohlcv-1m"):
            raise ValueError("Unsupported schema")
        self.kind = kind
        self.series = defaultdict(dict)
        self.invalid = 0
        self.duplicates = 0
        for r in rows:
            symbol = r["symbol"]
            if symbol not in SYMBOLS:
                raise ValueError("Unexpected symbol")
            at = _minute(r["ts_recv"] if kind=="bbo-1m" else r["ts_event"])
            if not START <= at < END:
                raise ValueError("Outside frozen pilot window")
            # BBO timestamp denotes interval END; bar timestamp denotes START.
            try:
                if kind=="bbo-1m":
                    bid,ask=_price(r["bid_px_00"]),_price(r["ask_px_00"])
                    if ask<bid or number(r["bid_sz_00"])<=0 or number(r["ask_sz_00"])<=0:
                        raise ValueError("Non-tradable snapshot")
                    v=(bid,ask)
                else:
                    o,h,l,c=(_price(r[k]) for k in ("open","high","low","close"))
                    if l>min(o,c) or h<max(o,c) or number(r["volume"])<=0:
                        raise ValueError("Invalid bar")
                    v=(o,h,l,c)
            except (ValueError,KeyError):
                self.invalid+=1
                continue
            if at in self.series[symbol]:
                if self.series[symbol][at]!=v:
                    raise ValueError("Conflicting duplicate")
                self.duplicates+=1
                continue
            self.series[symbol][at]=v
        self.times={s:sorted(d) for s,d in self.series.items()}

    def snapshot_after(self,symbol,signal_at):
        """First interval-end strictly after signal, within one minute."""
        if self.kind!="bbo-1m":
            raise ValueError("BBO required")
        ts=self.times.get(symbol,[])
        i=bisect_right(ts,signal_at)
        if i==len(ts) or ts[i]-signal_at>MINUTE:
            return None
        return ts[i],self.series[symbol][ts[i]]

    def close_known_by(self,symbol,checkpoint):
        """Only an entire minute bar ending by checkpoint; never future close."""
        if self.kind!="ohlcv-1m":
            raise ValueError("OHLCV required")
        ts=self.times.get(symbol,[])
        i=bisect_right(ts,checkpoint-MINUTE)-1
        if i<0 or checkpoint-(ts[i]+MINUTE)>=MINUTE:
            return None
        return ts[i]+MINUTE,self.series[symbol][ts[i]][3]

def checkpoint_proxy(quotes,symbol,entry_signal,exit_signal,cost_pct="0.002427"):
    """Hypothetical ask-in/bid-out, no liquidity or freshness certification."""
    if exit_signal<=entry_signal:
        raise ValueError("Invalid chronology")
    cost=number(cost_pct)
    if cost<0:
        raise ValueError("Negative cost")
    a=quotes.snapshot_after(symbol,entry_signal)
    b=quotes.snapshot_after(symbol,exit_signal)
    if a is None or b is None or b[0]<=a[0]:
        return None
    return {"entry_at":a[0],"exit_at":b[0],
            "estimated_net_pct":100*(b[1][0]/a[1][1]-1)-cost,
            "actual_fill":False,"quote_freshness_verified":False}

def from_csv_files(paths,kind):
    def rows():
        for path in paths:
            with open(path,newline="",encoding="utf-8-sig") as f:
                yield from csv.DictReader(f)
    return PilotSeries(rows(),kind)
