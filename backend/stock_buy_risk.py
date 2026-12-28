"""Conservative sizing for new stock orders in the original TradeBot."""

from decimal import Decimal, InvalidOperation, ROUND_DOWN

MAX_EQUITY_RISK = Decimal("0.005")
ROUND_TRIP_COST_ALLOWANCE = Decimal("0.003")


def valid_equity_fraction(cap, *, configurable=False):
    if not cap.is_finite():
        return False
    if configurable:
        return Decimal(".005") <= cap <= 1 and cap % Decimal(".005") == 0
    return cap in (MAX_EQUITY_RISK, Decimal(".02"))


def cap_stock_buy_notional(*, requested, equity, cash, buying_power,
                           stop_distance_pct, minimum_order, max_equity_fraction=MAX_EQUITY_RISK, configurable_equity_cap=False):
    """Cap cash exposure including the round-trip cost allowance."""
    try:
        requested, equity, cash, buying_power, stop_pct, minimum_order, equity_fraction = (
            Decimal(str(value)) for value in (
                requested, equity, cash, buying_power, stop_distance_pct, minimum_order, max_equity_fraction
            )
        )
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("BUY BLOCKED | invalid stock sizing input") from None

    values = (requested, equity, cash, buying_power, stop_pct, minimum_order)
    if any(not value.is_finite() or value <= 0 for value in values) or stop_pct >= 100:
        raise ValueError("BUY BLOCKED | invalid stock sizing input")

    if not valid_equity_fraction(equity_fraction, configurable=configurable_equity_cap is True):
        raise ValueError("BUY BLOCKED | invalid equity cap")
    cost_multiplier = 1 + ROUND_TRIP_COST_ALLOWANCE
    cash_limit = min(cash, buying_power) / cost_multiplier
    risk_limit = equity * equity_fraction / cost_multiplier
    amount = min(requested, cash_limit, risk_limit).quantize(
        Decimal("0.01"), rounding=ROUND_DOWN
    )
    if amount < minimum_order:
        raise ValueError("BUY BLOCKED | risk-capped stock order below minimum")
    return float(amount)
