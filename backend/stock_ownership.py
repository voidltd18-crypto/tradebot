"""Verify the first bot purchase of a stock from a known flat position."""

from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import json
from uuid import uuid4

from backend.stock_broker_state import open_stock_orders

_TERMINAL_ORDER_STATUSES = {"filled", "canceled", "expired", "rejected"}


def init_stock_ownership(conn):
    from backend.stock_exit_reservation import init_exit_schema
    init_exit_schema(conn)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS stock_ownership_intents (
            symbol TEXT PRIMARY KEY,
            account_id TEXT NOT NULL,
            client_order_id TEXT NOT NULL UNIQUE,
            notional TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS stock_ownership_resolutions (
            client_order_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            account_id TEXT NOT NULL,
            notional TEXT NOT NULL,
            created_at TEXT NOT NULL,
            resolved_at TEXT NOT NULL,
            evidence TEXT NOT NULL
        )
    """)


def _position_quantity(broker, symbol):
    positions = [Decimal(p.qty) for p in broker.get_all_positions() if p.symbol == symbol]
    if len(positions) > 1:
        raise ValueError("Ambiguous broker position")
    return positions[0] if positions else Decimal(0)


def _intent(conn, symbol):
    return conn.execute(
        "SELECT account_id, client_order_id, notional, created_at "
        "FROM stock_ownership_intents WHERE symbol = ?", (symbol,),
    ).fetchone()


def _fill_activities(broker, created):
    activities = []
    params = {"activity_types": "FILL", "after": created, "direction": "asc", "page_size": 100}
    seen_tokens = set()
    for _ in range(10):
        page = broker.get("/account/activities", data=dict(params))
        if not isinstance(page, list) or len(page) > 100 or not all(isinstance(row, dict) for row in page):
            raise ValueError("Malformed fill activity page")
        activities.extend(page)
        if len(page) < 100:
            return activities
        token = page[-1].get("id")
        if not token or token in seen_tokens:
            raise ValueError("Fill activity pagination stalled")
        seen_tokens.add(token)
        params["page_token"] = token
    raise ValueError("Fill activity pagination limit reached")


def _flat_and_clear(broker, symbol, account_id):
    return (
        str(broker.get_account().id) == str(account_id)
        and _position_quantity(broker, symbol) == 0
        and not open_stock_orders(broker, symbol)
    )


def _resolved_buy(broker, symbol, intent):
    account_id, client_id, notional, created = intent
    order = broker.get_order_by_client_id(client_id)
    status = _value(order.status)
    if (order.client_order_id != client_id or order.symbol != symbol
            or _value(order.side) != "buy" or order.created_at < datetime.fromisoformat(created)
            or Decimal(order.notional) != Decimal(notional)
            or status not in {"filled", "canceled", "expired", "rejected"}):
        return None

    filled = Decimal(order.filled_qty)
    if not filled.is_finite() or filled < 0 or (status == "filled" and filled == 0):
        return None

    activities = _fill_activities(broker, created)
    fills = {}
    for activity in activities:
        if activity.get("symbol") not in (None, "", symbol):
            continue
        side = activity.get("side")
        order_id = activity.get("order_id")
        if (activity.get("symbol") != symbol or activity.get("activity_type") != "FILL"
                or activity.get("account_id") not in (None, account_id)
                or not order_id or side not in {"buy", "sell"}
                or (side == "buy") != (order_id == str(order.id))):
            return None
        qty, cumulative = Decimal(activity["qty"]), Decimal(activity["cum_qty"])
        if not (qty.is_finite() and cumulative.is_finite() and 0 < qty <= cumulative):
            return None
        execution = (order_id, side, cumulative, qty, activity["transaction_time"])
        if not activity["id"] or fills.setdefault(activity["id"], execution) != execution:
            return None

    cumulative_by_order = {}
    inventory = Decimal(0)
    for order_id, side, cumulative, qty, stamp in sorted(
        fills.values(), key=lambda execution: (
            datetime.fromisoformat(execution[4]), execution[2]
        ),
    ):
        order_total = cumulative_by_order.get(order_id, Decimal(0)) + qty
        if order_total != cumulative or datetime.fromisoformat(stamp) < datetime.fromisoformat(created):
            return None
        cumulative_by_order[order_id] = order_total
        inventory += qty if side == "buy" else -qty
        if inventory < 0:
            return None
    if cumulative_by_order.get(str(order.id), Decimal(0)) != filled or inventory != 0:
        return None
    return json.dumps({"status": status, "orderId": str(order.id), "filledQty": str(filled),
                       "fills": list(fills.items())}, default=str)


def _resolved_closed_bot_cycle(connect, broker, symbol, intent):
    """Alternative flat-only proof from independent broker order records.

    An already-accounted bot exit can close the lifecycle even if the activity
    feed cannot reconstruct its exact chronological sequence. Never grant
    ownership or release an open/ambiguous order using this proof.
    """
    account_id, client_id, notional, created = intent
    if not _flat_and_clear(broker, symbol, account_id):
        return None, "not_flat_or_open_order"
    buy = broker.get_order_by_client_id(client_id)
    try:
        start = datetime.fromisoformat(created)
        buy_status = _value(buy.status)
        bought = Decimal(str(buy.filled_qty))
        if (not buy.id or buy.client_order_id != client_id or buy.symbol != symbol
                or _value(buy.side) != "buy" or buy_status not in _TERMINAL_ORDER_STATUSES
                or buy.created_at < start or Decimal(str(buy.notional)) != Decimal(notional)
                or not bought.is_finite() or bought <= 0):
            return None, "purchase_identity_or_terminal_quantity_unverified"
    except (AttributeError, TypeError, ValueError, ArithmeticError):
        return None, "purchase_record_malformed"
    with closing(connect()) as conn:
        exits = conn.execute("""SELECT client_id,account_id,symbol,starting_qty,qty,created,
            broker_id,filled,terminal_status FROM stock_exit_intents WHERE buy_id=? ORDER BY created""",
            (client_id,)).fetchall()
    if not exits or len(exits) > 100:
        return None, "exit_ledger_missing_or_truncated"
    expected = {str(buy.id): (client_id, "buy", buy_status, bought)}
    remaining = bought
    for exit_id, acct, sym, starting, requested, at, broker_id, recorded, status in exits:
        if acct != account_id or sym != symbol:
            return None, "exit_account_or_symbol_mismatch"
        if status == "not_submitted" and not broker_id and recorded == "0":
            continue
        if status not in _TERMINAL_ORDER_STATUSES or not broker_id or recorded is None:
            return None, "exit_not_terminal_in_ledger"
        try:
            filled = Decimal(recorded)
            requested_qty = Decimal(requested)
            if (not filled.is_finite() or not requested_qty.is_finite() or
                    Decimal(starting) != remaining or not 0 <= filled <= requested_qty <= remaining
                    or (status == "filled" and filled != requested_qty)
                    or datetime.fromisoformat(at) < start):
                return None, "exit_ledger_quantity_or_sequence_mismatch"
            sell = broker.get_order_by_client_id(exit_id)
            if (str(sell.id) != str(broker_id) or not sell.id or sell.client_order_id != exit_id
                    or sell.symbol != symbol or _value(sell.side) != "sell"
                    or _value(sell.status) != status or Decimal(str(sell.qty)) != requested_qty
                    or Decimal(str(sell.filled_qty)) != filled
                    or sell.created_at < datetime.fromisoformat(at)
                    or str(sell.id) in expected):
                return None, "exit_broker_record_mismatch"
        except (AttributeError, TypeError, ValueError, ArithmeticError):
            return None, "exit_record_malformed"
        expected[str(sell.id)] = (exit_id, "sell", status, filled)
        remaining -= filled
    if remaining != 0:
        return None, "terminal_bot_exits_do_not_close_exact_quantity"
    # Query *all* orders for this symbol since reservation, not only the
    # client IDs in our ledger. Refuse missing/truncated or additional fills.
    orders = broker.get("/orders", data={"status": "all", "symbols": symbol,
        "after": created, "direction": "asc", "limit": 500})
    if not isinstance(orders, list) or not orders or len(orders) >= 500:
        return None, "order_history_unavailable_or_truncated"
    observed = {}
    for row in orders:
        try:
            oid = row["id"]
            qty = Decimal(str(row["filled_qty"]))
            status = row["status"]
            side = row["side"]
            if (not oid or row["symbol"] != symbol or not row["client_order_id"]
                    or status not in _TERMINAL_ORDER_STATUSES or side not in ("buy", "sell")
                    or not qty.is_finite() or qty < 0 or not row.get("created_at")
                    or datetime.fromisoformat(row["created_at"]) < start
                    or (status == "filled" and qty == 0)):
                return None, "order_history_malformed_or_nonterminal"
            sig = (row["client_order_id"], side, status, qty)
            if oid in observed:
                return None, "order_history_duplicate_identifier"
            observed[oid] = sig
            if oid in expected and sig != expected[oid]:
                return None, "order_history_detail_disagrees"
            if oid not in expected and qty != 0:
                return None, "unrelated_filled_order_in_history"
        except (AttributeError, KeyError, TypeError, ValueError, ArithmeticError):
            return None, "order_history_malformed"
    if not set(expected) <= set(observed) or not _flat_and_clear(broker, symbol, account_id):
        return None, "missing_order_or_position_changed"
    return json.dumps({"method":"terminal_bot_buy_and_exit_order_history",
        "status":buy_status,"orderId":str(buy.id),"filledQty":str(bought),
        "terminalOrders":[(k,*v[:3],str(v[3])) for k,v in expected.items()]},default=str), "verified"


def _resolved_external_flat_cycle(connect, broker, symbol, intent):
    """Archive a historical reservation after an independently verified flat reset.

    External trades never establish bot ownership. A complete, terminal broker
    order history can establish only that an old reservation has ended. Do not
    erase ambiguous, partially filled, nonterminal or inconsistent records.
    """
    account_id, client_id, notional, created = intent
    if not _flat_and_clear(broker, symbol, account_id):
        return None, "not_flat_or_open_order"
    start = datetime.fromisoformat(created)
    buy = broker.get_order_by_client_id(client_id)
    bought = Decimal(str(buy.filled_qty))
    if (not buy.id or buy.client_order_id != client_id or buy.symbol != symbol
            or _value(buy.side) != "buy" or _value(buy.status) != "filled"
            or buy.created_at < start or Decimal(str(buy.notional)) != Decimal(notional)
            or not bought.is_finite() or bought <= 0):
        return None, "original_purchase_unverified"
    # This recovery path is for an external/manual close, not for replacing
    # the stricter accounting recovery of a pending or recorded broker exit.
    with closing(connect()) as conn:
        linked = conn.execute("""SELECT 1 FROM stock_exit_intents WHERE buy_id=?
            AND (terminal_status IS NULL OR terminal_status != 'not_submitted'
                 OR broker_id IS NOT NULL OR filled IS NULL OR filled != '0') LIMIT 1""",
            (client_id,)).fetchone()
    if linked:
        return None, "bot_exit_requires_existing_reconciliation"
    orders = broker.get("/orders", data={"status":"all","symbols":symbol,
        "after":created,"direction":"asc","limit":500})
    if not isinstance(orders,list) or not orders or len(orders)>=500:
        return None, "order_history_unavailable_or_truncated"
    seen, clients, fills, detail_fills = set(), set(), [], []
    timestamp_differences = []
    original_seen = False
    external_sell = False
    for row in orders:
        if not isinstance(row,dict):
            return None, "order_history_malformed"
        oid, cid = row.get("id"), row.get("client_order_id")
        side,status = row.get("side"),row.get("status")
        qty = Decimal(str(row.get("filled_qty")))
        ordered_at = datetime.fromisoformat(row["created_at"])
        if (not oid or not cid or oid in seen or cid in clients or row.get("symbol") != symbol
                or side not in ("buy","sell") or status not in _TERMINAL_ORDER_STATUSES
                or not qty.is_finite() or qty < 0 or ordered_at < start
                or (status=="filled" and qty==0)):
            return None, "order_history_identity_status_or_quantity_invalid"
        seen.add(oid)
        clients.add(cid)
        # Require fully filled execution records in this alternative proof.
        # Original partial fills and accounted bot exits use the earlier path.
        if qty and status != "filled":
            return None, "partially_filled_terminal_order"
        detail = buy if cid==client_id else broker.get_order_by_client_id(cid)
        # Verify the economic facts exactly. The broker's direct payload
        # may report a different timestamp than its list endpoint. Both
        # timelines must independently be post-reservation, fully closed,
        # and have the same execution sequence; never round quantities.
        checks = {"id":str(detail.id)==oid,"client_id":detail.client_order_id==cid,
                  "symbol":detail.symbol==symbol,"side":_value(detail.side)==side,
                  "status":_value(detail.status)==status,
                  "filled_qty":Decimal(str(detail.filled_qty))==qty,
                  "created_at":detail.created_at==ordered_at}
        detail_created = detail.created_at
        detail_filled = None
        if qty:
            listed_filled_at=datetime.fromisoformat(row["filled_at"])
            detail_filled=detail.filled_at
            checks["filled_at"]=detail_filled==listed_filled_at
        if not all(checks.values()):
            differences=",".join(k for k,v in checks.items() if not v)
            raw=broker.get("/orders:by_client_order_id",data={"client_order_id":cid})
            if (not isinstance(raw,dict) or raw.get("id")!=oid or raw.get("client_order_id")!=cid
                    or raw.get("symbol")!=symbol or raw.get("side")!=side or raw.get("status")!=status
                    or Decimal(str(raw.get("filled_qty")))!=qty):
                return None, "order_detail_disagrees:"+differences
            if cid==client_id and Decimal(str(raw.get("notional")))!=Decimal(notional):
                return None, "original_raw_notional_mismatch"
            detail_created=datetime.fromisoformat(raw["created_at"])
            if qty:
                detail_filled=datetime.fromisoformat(raw["filled_at"])
            if detail_created!=ordered_at or (qty and detail_filled!=listed_filled_at):
                timestamp_differences.append((oid,ordered_at.isoformat(),detail_created.isoformat(),
                    listed_filled_at.isoformat() if qty else None,detail_filled.isoformat() if qty else None))
        if detail_created<start:
            return None, "detail_order_predates_reservation"
        if cid==client_id:
            if oid!=str(buy.id) or side!="buy" or qty!=bought:
                return None, "original_purchase_history_mismatch"
            original_seen=True
        elif cid.startswith(("tradebot-stock-","tradebot-exit-")):
            # Another bot reservation or exit is not an external transaction
            # and must be resolved through the appropriate ledger.
            return None, "another_bot_order_in_history"
        if qty:
            filled_at=datetime.fromisoformat(row["filled_at"])
            if filled_at<ordered_at or detail_filled is None or detail_filled<detail_created:
                return None, "fill_completion_time_unverified"
            fills.append((filled_at,oid,side,qty))
            detail_fills.append((detail_filled,oid,side,qty))
            if cid!=client_id and side=="sell":
                external_sell=True
    if not original_seen or not external_sell:
        return None, "original_purchase_or_external_sell_missing"
    def verify_timeline(records):
        inventory=Decimal(0)
        sides_by_time={}
        sequence=[]
        for stamp,oid,side,qty in sorted(records):
            if sides_by_time.setdefault(stamp,side)!=side:
                return None
            inventory+=qty if side=="buy" else -qty
            if inventory<0:
                return None
            sequence.append(oid)
        return sequence if inventory==0 else None

    primary_sequence=verify_timeline(fills)
    detail_sequence=verify_timeline(detail_fills)
    if not primary_sequence or primary_sequence!=detail_sequence or not _flat_and_clear(broker,symbol,account_id):
        return None,"inventory_or_dual_execution_sequence_unverified"
    if timestamp_differences:
        print(f"STOCK INTENT DUAL TIMELINES VERIFIED | symbol={symbol} orders_with_timestamp_differences={len(timestamp_differences)}",flush=True)
    return json.dumps({"method":"terminal_external_flat_order_history",
        "originalOrderId":str(buy.id),"originalFilledQty":str(bought),
        "terminalFillOrders":[(stamp.isoformat(),oid,side,str(qty)) for stamp,oid,side,qty in fills],
        "detailFillOrders":[(stamp.isoformat(),oid,side,str(qty)) for stamp,oid,side,qty in detail_fills],
        "timestampDisagreements":timestamp_differences,"ownershipGranted":False},default=str),"verified"


def _flat_resolution(connect, broker, symbol, intent):
    """Resolve only terminal, independently verified flat reservations."""
    try:
        proof = _resolved_buy(broker, symbol, intent)
        if proof:
            return proof
    except Exception as exc:
        print(f"STOCK INTENT ACTIVITY CHECK | symbol={symbol} status=unverified type={type(exc).__name__}",flush=True)
    try:
        proof, reason = _resolved_closed_bot_cycle(connect, broker, symbol, intent)
        if proof:
            return proof
    except Exception as exc:
        reason = f"broker_or_ledger_error:{type(exc).__name__}"
    try:
        proof, external_reason = _resolved_external_flat_cycle(connect,broker,symbol,intent)
        if proof:
            return proof
    except Exception as exc:
        external_reason = f"broker_or_ledger_error:{type(exc).__name__}"
    print(f"STOCK INTENT RECONCILIATION | symbol={symbol} status=blocked reason={reason} external_reason={external_reason}",flush=True)
    return None


def abort_unsubmitted_purchase(connect, client_id):
    """Release only this invocation's positively known unsubmitted reservation.

    Never invoke once submit_order has been called, even if its response failed.
    """
    with closing(connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("""SELECT symbol,account_id,client_order_id,notional,created_at
                              FROM stock_ownership_intents WHERE client_order_id=?""",(client_id,)).fetchone()
        if row is None:
            return False
        symbol, acct, cid, amount, created = row
        conn.execute("INSERT INTO stock_ownership_resolutions VALUES (?,?,?,?,?,?,?)",
            (cid,symbol,acct,amount,created,datetime.now(timezone.utc).isoformat(),
             json.dumps({"method":"never_submitted","status":"not_submitted"})))
        deleted = conn.execute("DELETE FROM stock_ownership_intents WHERE client_order_id=?",(cid,)).rowcount
    if deleted:
        print(f"STOCK INTENT RECONCILED | symbol={symbol} method=never_submitted",flush=True)
    return deleted == 1


def reserve_stock_purchase(connect, broker, symbol, notional, account_id, *, check_capacity=None, allow_verified_holdings=False):
    """Commit a unique client ID before submission and archive resolved intents."""
    if allow_verified_holdings and check_capacity is None:
        raise ValueError("BUY BLOCKED | Smart Portfolio requires verified capacity")
    with closing(connect()) as conn:
        intent = _intent(conn, symbol)
        others = conn.execute("SELECT symbol, account_id, client_order_id, notional, created_at "
                              "FROM stock_ownership_intents WHERE symbol != ? ORDER BY symbol", (symbol,)).fetchall()
    resolved = []
    if check_capacity is not None:
        # The original single-slot mode still requires each prior intent to be flat.
        # Opt-in multi-stock mode admits only separately verified existing bot holdings.
        if not check_capacity():
            raise ValueError("BUY BLOCKED | no verified stock capacity")
        for other_symbol, *prior in others:
            if prior[0] != str(account_id):
                raise ValueError("BUY BLOCKED | another stock intent belongs to a different account")
            if allow_verified_holdings:
                held = verified_stock_holding(connect, broker, other_symbol)
                if held is not None and held[1] == prior[1]:
                    continue
            if not _flat_and_clear(broker, other_symbol, account_id):
                raise ValueError("BUY BLOCKED | another stock intent occupies the slot or is unverified")
            proof = _flat_resolution(connect, broker, other_symbol, prior)
            if not proof or not _flat_and_clear(broker, other_symbol, account_id):
                raise ValueError("BUY BLOCKED | another stock intent is unresolved")
            resolved.append((other_symbol, prior, proof))
    if not _flat_and_clear(broker, symbol, account_id):
        raise ValueError("BUY BLOCKED | stock ownership requires a flat position and no open orders")
    evidence = None
    if intent is not None:
        if intent[0] == str(account_id):
            try:
                evidence = _flat_resolution(connect, broker, symbol, intent)
            except Exception as exc:
                raise ValueError("BUY BLOCKED | previous stock intent could not be verified") from exc
        if evidence is None or not _flat_and_clear(broker, symbol, account_id):
            raise ValueError("BUY BLOCKED | previous stock intent is unresolved")

    if allow_verified_holdings and not check_capacity():
        raise ValueError("BUY BLOCKED | stock capacity changed during reconciliation")
    client_id = "tradebot-stock-" + uuid4().hex
    created = datetime.now(timezone.utc).isoformat()
    with closing(connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if check_capacity is not None:
            current = conn.execute("SELECT symbol, account_id, client_order_id, notional, created_at "
                                   "FROM stock_ownership_intents WHERE symbol != ? ORDER BY symbol", (symbol,)).fetchall()
            if current != others or conn.execute("SELECT 1 FROM stock_emergency_latch").fetchone():
                raise ValueError("BUY BLOCKED | portfolio reservation changed or emergency stop active")
            if conn.execute("SELECT 1 FROM stock_exit_intents WHERE terminal_status IS NULL").fetchone():
                raise ValueError("BUY BLOCKED | exit unresolved")
            for other_symbol, (acct, old_id, amount, stamp), proof in resolved:
                conn.execute("INSERT INTO stock_ownership_resolutions VALUES (?,?,?,?,?,?,?)",
                             (old_id, other_symbol, acct, amount, stamp, created, proof))
                conn.execute("DELETE FROM stock_ownership_intents WHERE client_order_id=?", (old_id,))
        if _intent(conn, symbol) != intent:
            raise ValueError("BUY BLOCKED | stock intent changed during reconciliation")
        if intent is not None:
            old_account, old_id, old_notional, old_created = intent
            conn.execute("INSERT INTO stock_ownership_resolutions VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (old_id, symbol, old_account, old_notional, old_created, created, evidence))
            conn.execute("DELETE FROM stock_ownership_intents WHERE symbol = ?", (symbol,))
        conn.execute("INSERT INTO stock_ownership_intents VALUES (?, ?, ?, ?, ?)",
                     (symbol, str(account_id), client_id, str(notional), created))
    for other_symbol, _, proof in resolved:
        method = json.loads(proof).get("method", "activity_fills")
        print(f"STOCK INTENT RECONCILED | symbol={other_symbol} method={method}",flush=True)
    if evidence is not None:
        print(f"STOCK INTENT RECONCILED | symbol={symbol} method={json.loads(evidence).get('method','activity_fills')}",flush=True)
    return client_id


def _value(field):
    return getattr(field, "value", field)


def verified_stock_holding(connect, broker, symbol):
    """Require exclusive, exact inventory from a fully corroborated bot order."""
    try:
        with closing(connect()) as conn:
            intent = _intent(conn, symbol)
        if intent is None:
            return None
        account_id, client_id, notional, created = intent
        if str(broker.get_account().id) != account_id:
            return None
        position_qty = _position_quantity(broker, symbol)
        order = broker.get_order_by_client_id(client_id)
        if (order.client_order_id != client_id or order.symbol != symbol
                or _value(order.status) not in {"filled", "canceled", "expired"} or _value(order.side) != "buy"
                or order.created_at < datetime.fromisoformat(created)
                or Decimal(order.notional) != Decimal(notional)
                or not position_qty > 0):
            return None

        with closing(connect()) as conn:
            exits = dict(conn.execute("SELECT broker_id,filled FROM stock_exit_intents "
                "WHERE buy_id=? AND terminal_status IS NOT NULL AND broker_id IS NOT NULL", (client_id,)))
        expected = {str(order.id): Decimal(order.filled_qty)}
        expected.update({oid: Decimal(qty) for oid, qty in exits.items()})
        fills = {}
        for activity in _fill_activities(broker, created):
            if activity.get("symbol") not in (None, "", symbol):
                continue
            oid = activity.get("order_id")
            if (activity.get("symbol") != symbol or activity.get("activity_type") != "FILL"
                    or oid not in expected or activity.get("side") != ("buy" if oid == str(order.id) else "sell")
                    or activity.get("account_id") not in (None, account_id)):
                return None
            qty, cumulative = Decimal(activity["qty"]), Decimal(activity["cum_qty"])
            if not (qty.is_finite() and cumulative.is_finite() and 0 < qty <= cumulative):
                return None
            fill = (oid, cumulative, qty)
            if not activity["id"] or fills.setdefault(activity["id"], fill) != fill:
                return None
        totals = dict.fromkeys(expected, Decimal(0))
        for oid, cumulative, qty in sorted(fills.values()):
            totals[oid] += qty
            if totals[oid] != cumulative:
                return None
        total = expected[str(order.id)] - sum(Decimal(qty) for qty in exits.values())
        if (totals == expected and total == position_qty == _position_quantity(broker, symbol)
                and str(broker.get_account().id) == account_id
                and not open_stock_orders(broker, symbol)):
            return total, client_id
    except Exception:
        # Broker errors and database failures must never grant ownership.
        return None
    return None

def verified_stock_quantity(connect, broker, symbol):
    holding = verified_stock_holding(connect, broker, symbol)
    return holding[0] if holding else None


def reconcile_stock_intents(connect, broker, account):
    """Audit current intents without releasing them or changing the ledger."""
    with closing(connect()) as conn:
        rows = conn.execute("SELECT symbol FROM stock_ownership_intents LIMIT 101").fetchall()
    results = {"checked": 0, "verifiedHeld": 0, "resolvedFlat": 0, "unverified": 0,
               "intentLimitReached": len(rows) > 100}
    for (symbol,) in rows[:100]:
        results["checked"] += 1
        if verified_stock_holding(connect, broker, symbol):
            results["verifiedHeld"] += 1
            continue
        try:
            with closing(connect()) as conn:
                intent = _intent(conn, symbol)
            if (intent and intent[0] == str(account.id)
                    and _flat_and_clear(broker, symbol, account.id)
                    and _flat_resolution(connect, broker, symbol, intent)
                    and _flat_and_clear(broker, symbol, account.id)):
                results["resolvedFlat"] += 1
                continue
        except Exception:
            pass
        results["unverified"] += 1
    return results
