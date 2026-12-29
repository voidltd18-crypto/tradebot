"""Display-only view of the broker's profit-only automated stock exit boundary."""

from decimal import Decimal, ROUND_CEILING
from math import isfinite

from backend.stock_buy_risk import ROUND_TRIP_COST_ALLOWANCE


def stock_sell_preview(*, quantity, entry, mark, stop, emergency_stop,
                       trail_active, trail_floor, owned_quantity=None,
                       execution_enabled=False, bid=None):
    # Keep legacy stop/trail arguments for callers, but they cannot authorize
    # a stock exit: the ordinary profit path requires the after-cost floor.
    # Separately enabled health exits require fresh, independently verified evidence.
    result = {
        "action": "HOLD",
        "reason": "Bot ownership unverified. Automatic selling is blocked.",
        "verifiedBotQuantity": str(owned_quantity) if owned_quantity is not None else None,
        "thresholdSignal": None,
        "estimatedNetPnl": None,
        "costAllowancePct": float(ROUND_TRIP_COST_ALLOWANCE * 100),
        "profitTargetPrice": None,
        "profitTargetPct": 2,
        "freshBid": None,
        "policy": "PROFIT_ONLY",
    }
    if not all(isfinite(value) and value > 0 for value in (quantity, entry, mark)):
        return result

    minimum = Decimal(str(entry)) * (Decimal("1.02") + ROUND_TRIP_COST_ALLOWANCE)
    tick = Decimal("0.01") if minimum >= 1 else Decimal("0.0001")
    target = minimum.quantize(tick, rounding=ROUND_CEILING)
    result["profitTargetPrice"] = float(target)
    if bid is not None and isfinite(bid) and bid > 0:
        result["freshBid"] = float(bid)
    proceeds, basis = quantity * mark, quantity * entry
    estimate = proceeds - basis - basis * float(ROUND_TRIP_COST_ALLOWANCE)
    if isfinite(estimate):
        result["estimatedNetPnl"] = round(estimate, 2)

    if owned_quantity is None:
        return result
    if not execution_enabled:
        result["reason"] = "Bot shares verified. Automated execution is paused or disabled."
    elif result["freshBid"] is None:
        result["reason"] = f"Bot shares verified. Waiting for a fresh bid; profit limit ${target}."
    elif Decimal(str(bid)) < target:
        result["reason"] = f"Holding: fresh bid below ${target} profit limit."
    else:
        result["thresholdSignal"] = "AFTER-COST PROFIT FLOOR MET"
        result["reason"] = f"Bid meets ${target} profit limit. Live ownership, session, order and sellable-quantity checks still required."
    return result
