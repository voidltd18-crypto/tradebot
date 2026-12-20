"""Offline independent price and fee reconciliation; never calls a broker.

CSV inputs must come from independently authenticated exports. Source names
alone do not prove independence. Preserve raw exports and hashes separately.
"""
import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from .portfolio import number, time

@dataclass(frozen=True)
class Quote:
    symbol: str
    at: object
    bid: Decimal
    ask: Decimal

class Quotes:
    def __init__(self, rows):
        self.by_symbol = defaultdict(list)
        seen = set()
        for row in rows:
            q = Quote(row["symbol"], time(row["timestamp_utc"]),
                      number(row["bid"]), number(row["ask"]))
            key = (q.symbol,q.at)
            if not q.symbol or q.bid <= 0 or q.ask < q.bid or key in seen:
                raise ValueError("Invalid or duplicate quote")
            seen.add(key)
            self.by_symbol[q.symbol].append(q)
        for series in self.by_symbol.values():
            series.sort(key=lambda q:q.at)

    def after(self,symbol,signal_at,max_delay_seconds=60):
        """First strictly later quote, no nearest future beyond deadline."""
        if max_delay_seconds <= 0:
            raise ValueError("Positive delay required")
        for q in self.by_symbol.get(symbol, ()):
            if q.at > signal_at:
                return q if q.at <= signal_at+timedelta(seconds=max_delay_seconds) else None
        return None

def fee_totals(rows):
    """Aggregate itemized fees by hashed broker order and currency.

    Zero must be explicitly present; absent orders are unknown. Never mix FX.
    Unique fee activity IDs prevent double-counting partially filled orders.
    """
    totals = defaultdict(Decimal)
    seen = set()
    for row in rows:
        activity = row["activity_id"]
        order = row["order_id_sha256"].lower()
        currency = row["currency"]
        fee = number(row["fee"])
        if not activity or activity in seen or len(order)!=64 or any(c not in "0123456789abcdef" for c in order) or len(currency)!=3 or not currency.isupper() or not currency.isalpha() or fee<0:
            raise ValueError("Invalid or duplicate fee activity")
        seen.add(activity)
        totals[(order,currency)] += fee
    return dict(totals)

def read_csv(path):
    with open(path,"rb") as f:
        raw=f.read()
    import io
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))),sha256(raw).hexdigest()

def promotion_blockers(*, independent_prices=False, broker_fees=False,
                       point_in_time_features=False, positive_validation=False,
                       positive_unseen_test=False, execution_risk_verified=False,
                       reconciled_portfolio=False):
    """Conservative research evidence gate; never authorizes deployment."""
    gates = locals()
    return tuple(k for k,v in gates.items() if v is not True)
