"""Offline broker evidence audit. No network, no orders, no account identifiers in output."""
import hashlib
import json
import re
import zipfile
from collections import Counter, defaultdict, deque
from datetime import datetime, date
from decimal import Decimal as D
from pathlib import Path

START, END = "2026-04-01", "2026-07-01"
def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def money(value):
    n = D(str(value))
    if not n.is_finite():
        raise ValueError("Nonfinite amount")
    return n

def in_window(day):
    return START <= day < END

def audit(path):
    groups = defaultdict(list)
    fees = []
    accounts = set()
    documents = set()
    duplicates = 0
    fee_keys = set()
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            if entry.file_size > 8_000_000:
                raise ValueError("Oversized document")
            raw = archive.read(entry)
            fingerprint = hashlib.sha256(raw).hexdigest()
            if fingerprint in documents:
                duplicates += 1
                continue
            documents.add(fingerprint)
            doc = json.loads(raw)
            if doc["currency"] != "USD":
                raise ValueError("Currency mismatch")
            accounts.add(digest(str(doc["account_no"])))
            for x in doc["trade_activities"]:
                if in_window(x["trade_date"]):
                    if not x["execution_id"] or not x["order_id"]:
                        raise ValueError("Missing execution identifiers")
                    groups[digest(x["execution_id"])].append(x)
            for x in doc["fee_activities"]:
                m = re.search(r"(\d{4}-\d{2}-\d{2})", x["description"])
                day = m[1] if m else doc["creation_date"][:10]
                if not in_window(day):
                    continue
                if x["status"] != "executed" or x["entry_type"] != "FEE":
                    raise ValueError("Unknown fee state")
                kind = re.match(r"(REG|TAF|CAT) fee", x["description"])
                category = kind[1] if kind else ("funding_conversion" if x["description"].startswith("Funding Wallet incoming alpaca conversion fee") else "other")
                # Fee rows lack a broker fee ID. Distinct documents with identical fee text
                # cannot safely be collapsed; quarantine ambiguity rather than guess.
                key = (day, x["description"], x["gross_amount"])
                if key in fee_keys:
                    raise ValueError("Ambiguous repeated fee")
                fee_keys.add(key)
                fees.append([day, category, str(money(x["gross_amount"])), "description_date" if m else "document_date"])
    if len(accounts) != 1:
        raise ValueError("Expected one account")
    fills = []
    cancellations = duplicate_rows = 0
    keys = ("order_id", "symbol", "side", "price", "executed_at")
    for identifier, raw in sorted(groups.items()):
        unique = {json.dumps(x, sort_keys=True): x for x in raw}
        duplicate_rows += len(raw) - len(unique)
        live = [x for x in unique.values() if x["status"] == "executed"]
        canceled = [x for x in unique.values() if x["status"] == "canceled"]
        if len(live) + len(canceled) != len(unique):
            raise ValueError("Unknown execution state")
        for c in canceled:
            match = [x for x in live if all(x[k] == c[k] for k in keys)
                     and money(x["qty"]) == -money(c["qty"])
                     and money(x["gross_amount"]) == -money(c["gross_amount"])]
            if len(match) != 1:
                raise ValueError("Ambiguous cancellation")
            live.remove(match[0])
            cancellations += 1
        if not live:
            continue
        if len(live) != 1:
            raise ValueError("Conflicting execution ID")
        x = live[0]
        q,p,g,n = (money(x[k]) for k in ("qty","price","gross_amount","net_amount"))
        ts = datetime.fromisoformat(x["executed_at"])
        if (ts.tzinfo is None or not in_window(ts.date().isoformat()) or
            x["side"] not in ("buy","sell") or q == 0 or p <= 0 or
            (q > 0) != (x["side"] == "buy") or (g > 0) != (q > 0) or
            abs(abs(q)*p-abs(g)) > D(".005") or x["asset_type"] != "E" or
            x["fees"] or g != n):
            raise ValueError("Execution economics failed validation")
        fills.append([identifier,digest(x["order_id"]),x["symbol"],x["side"],str(abs(q)),str(p),str(abs(g)),x["trade_date"],ts.isoformat(),bool(canceled)])
    fills.sort(key=lambda r:(datetime.fromisoformat(r[8]),r[0]))
    fees.sort()
    lots = fifo(fills)
    totals = defaultdict(D)
    for r in fills:
        totals[r[3]] += money(r[6])
    kinds = defaultdict(D)
    for _,k,v,_ in fees:
        kinds[k] += money(v)
    metrics = dict(documents=len(documents),duplicate_documents=duplicates,
                   raw_execution_rows=sum(map(len, groups.values())),duplicate_execution_rows=duplicate_rows,
                   canceled_pairs=cancellations,fills=len(fills),orders=len({r[1] for r in fills}),
                   sides=dict(Counter(r[3] for r in fills)),first_date=min(r[7] for r in fills),last_date=max(r[7] for r in fills),
                   symbols=len({r[2] for r in fills}),turnover_usd=str(sum(totals.values())),
                   side_notional_usd={k:str(v) for k,v in totals.items()},
                   fee_rows=len(fees),fee_total_usd=str(sum(kinds.values())),fee_by_kind_usd={k:str(v) for k,v in kinds.items()},
                   fee_rows_by_kind=dict(Counter(r[1] for r in fees)),
                   regulatory_fee_bps_of_turnover=str((sum(kinds[k] for k in ("REG","TAF","CAT"))/sum(totals.values())*10000).quantize(D(".0001"))),
                   fifo=lots,actual_fills=True,fees_actual_reported=True,opening_inventory_known=False,
                   ownership="unverified_pending_exact_order_join",holdout_accessed=False,promotion_eligible=False)
    return dict(metrics=metrics,fills=fills,fees=fees)

def fifo(fills):
    """Conditional zero-opening FIFO; book cash not price*qty to retain broker rounding."""
    queues=defaultdict(deque)
    matches=unmatched_sells=matched_sell_fills=0
    cost=proceeds=unmatched_proceeds=D(0)
    for r in fills:
        q,amount=money(r[4]),money(r[6])
        if r[3]=="buy":
            queues[r[2]].append([q,amount])
            continue
        remaining=q
        queue=queues[r[2]]
        while remaining and queue:
            available,basis=queue[0]
            take=min(available,remaining)
            consumed=basis if take==available else basis*take/available
            cost+=consumed
            proceeds+=amount*take/q
            matches+=1
            available-=take
            remaining-=take
            if available:
                queue[0]=[available,basis-consumed]
            else:
                queue.popleft()
        if remaining<q:
            matched_sell_fills+=1
        if remaining:
            unmatched_sells+=1
            unmatched_proceeds+=amount*remaining/q
    def usd(n): return str(D(n).quantize(D(".01")))
    return dict(match_segments=matches,sell_fills_with_match=matched_sell_fills,
                sell_fills_with_unmatched_quantity=unmatched_sells,unmatched_sell_proceeds_usd=usd(unmatched_proceeds),
                remaining_buy_lots=sum(map(len,queues.values())),remaining_buy_basis_usd=usd(sum(b for q in queues.values() for _,b in q)),
                matched_cost_usd=usd(cost),matched_proceeds_usd=usd(proceeds),conditional_gross_pnl_usd=usd(proceeds-cost),
                verified_realized_pnl=False,fees_allocated=False)

if __name__=="__main__":
    import sys
    print(json.dumps(audit(Path(sys.argv[1])),allow_nan=False))
