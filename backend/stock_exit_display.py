"""Read-only stock exit presentation for the authenticated fast dashboard.

Uses the existing profit-only sell preview and broker cost basis. A captured
bid or ownership check is not a sell authorization; execution re-verifies it.
No order, broker, database or research calls.
"""
from datetime import datetime, timezone
from math import isfinite
from backend.stock_sell_preview import stock_sell_preview

DISPLAY_MAX_AGE_SECONDS = 75


def _finite(value, positive=False):
    if isinstance(value, bool) or value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if isfinite(value) and (not positive or value > 0) else None


def _fresh(timestamp, now):
    try:
        stamp = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        return stamp.tzinfo is not None and 0 <= (now - stamp).total_seconds() <= DISPLAY_MAX_AGE_SECONDS
    except (TypeError, ValueError, OverflowError):
        return False


def stock_exit_display(position, evidence, *, market, execution_enabled, now=None):
    """Never attach a previous holding's exit state to a different holding."""
    now = now or datetime.now(timezone.utc)
    if position.get("assetClass") != "us_equity":
        return None
    entry = _finite(position.get("entry"), positive=True)
    qty = _finite(position.get("qty"), positive=True)
    mark = _finite(position.get("price"), positive=True)
    valid_evidence = bool(evidence and evidence.get("qty") == qty and evidence.get("entry") == entry
                          and _fresh(evidence.get("checkedAt"), now))
    owned = (evidence.get("owned") is True) if valid_evidence else None
    bid_at = evidence.get("quoteTimestamp") if valid_evidence else None
    bid = _finite(evidence.get("bid"), positive=True) if valid_evidence and _fresh(bid_at, now) else None
    market = market or {}
    market_open = market.get("alpacaOpen") if _fresh(market.get("timestamp"), now) else None
    if type(market_open) is not bool:
        market_open = None

    # Reuse the exact sell-preview price rounding and cost allowance. The
    # position mark is illustrative; the order requires a separate fresh bid.
    preview = stock_sell_preview(quantity=qty or 0, entry=entry or 0,
        mark=mark or entry or 0, stop=0, emergency_stop=0, trail_active=False,
        trail_floor=0, owned_quantity=qty if owned is True else None,
        execution_enabled=execution_enabled, bid=bid)
    target = _finite(preview.get("profitTargetPrice"), positive=True)
    cost_pct = preview["costAllowancePct"]
    net_pct = ((mark / entry - 1) * 100 - cost_pct) if mark and entry else None
    at_target = qty * (target - entry - entry * cost_pct / 100) if target and qty and entry else None
    distance = max(0, target - mark) if target and mark else None
    progress = max(0, min(100, (mark - entry) / (target - entry) * 100)) if mark and entry and target and target > entry else None

    if target is None:
        state, reason = "TARGET UNAVAILABLE", "Waiting for valid broker entry price and quantity."
    elif not execution_enabled:
        state, reason = "AUTO SELL PAUSED", "Automatic execution is not enabled."
    elif owned is not True:
        state, reason = "OWNERSHIP CHECK REQUIRED", "Automatic selling requires a freshly verified bot-owned holding. Manual holdings are protected."
    elif market_open is False:
        state, reason = "MARKET CLOSED", "Automatic stock exits require the regular market session."
    elif market_open is None:
        state, reason = "MARKET CHECK REQUIRED", "Waiting for a current broker market-clock reading."
    elif bid is None:
        state, reason = "WAITING FOR BID", "Waiting for a current bid (the price buyers are offering)."
    elif bid < target:
        state, reason = "HOLD — TARGET NOT REACHED", f"Buyer bid ${bid:.2f} is below the ${target:.2f} profit target."
    else:
        state, reason = "TARGET REACHED — CHECKS REQUIRED", "Current bid meets the target; TradeBot must still verify the position, session, open orders and sellable quantity before submitting a limit sell."

    return {
        "policy": "PROFIT_ONLY", "state": state, "reason": reason,
        "targetPrice": target, "netTargetPct": preview["profitTargetPct"],
        "estimatedCostPct": cost_pct, "currentBid": bid,
        "bidAt": bid_at if bid is not None else None,
        "ownershipVerified": owned, "marketOpen": market_open,
        "executionEnabled": execution_enabled, "checkedAt": evidence.get("checkedAt") if valid_evidence else None,
        "priceRemaining": distance, "percentRemaining": distance / mark * 100 if distance is not None and mark else None,
        "progressPct": progress, "estimatedNetPnl": preview["estimatedNetPnl"] if mark is not None else None,
        "estimatedNetPnlPct": net_pct, "estimatedNetPnlAtTarget": at_target,
    }


def with_stock_exit_displays(snapshot, cache, *, market, execution_enabled, now=None):
    if not snapshot or not snapshot.get("ok") or not isinstance(snapshot.get("positionDetails"), list):
        return snapshot
    rows = []
    for position in snapshot["positionDetails"]:
        row = dict(position)
        if row.get("assetClass") == "us_equity":
            try:
                row["exitDisplay"] = stock_exit_display(row, cache.get(row.get("symbol")),
                    market=market, execution_enabled=execution_enabled, now=now)
            except (ArithmeticError, ValueError, TypeError, KeyError):
                # Exit diagnostics are optional, never fail the balance response.
                row["exitDisplay"] = None
        rows.append(row)
    return {**snapshot, "positionDetails": rows}
