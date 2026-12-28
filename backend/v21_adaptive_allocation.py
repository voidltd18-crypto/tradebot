"""Sizing only: consumes already qualified, current scanner evidence.

A bounded heuristic, not a forecast or a stop-loss risk model. All amounts
include a separate round-trip cost allowance and remain subject to broker,
ownership, capacity and final quote gates. No API calls or order submission.
"""
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from backend.stock_buy_risk import ROUND_TRIP_COST_ALLOWANCE

CENT = Decimal("0.01")
VERSION = "V21_ADAPTIVE"
MIN_CURVE_SAMPLES = 3


def number(value, low=0, high=None):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("BUY BLOCKED | invalid adaptive allocation evidence") from None
    if not result.is_finite() or result < low or (high is not None and result > high):
        raise ValueError("BUY BLOCKED | invalid adaptive allocation evidence")
    return result


def size_order(*, config, equity, protected_cash, scan, requested=None):
    evidence = scan.get("adaptiveAllocationEvidence")
    if not isinstance(evidence, dict) or evidence.get("version") != VERSION:
        raise ValueError("BUY BLOCKED | adaptive allocation evidence unavailable")
    if evidence.get("symbol") != scan.get("symbol") or evidence.get("quoteTimestamp") != scan.get("quoteTimestamp"):
        raise ValueError("BUY BLOCKED | adaptive allocation evidence mismatched")
    if evidence.get("equityCapPct") != float(config.equity_cap * 100) or evidence.get("legacyCashLimit") is not config.legacy_cash_limit or evidence.get("weightPct") != float(config.weight_pct):
        raise ValueError("BUY BLOCKED | adaptive allocation settings changed")
    absolute = number(evidence.get("rawScore"), 0, 1)
    confidence = number(evidence.get("confidence"), 0, 1)
    metrics = scan.get("v16CurveMetrics")
    if not isinstance(metrics, dict):
        raise ValueError("BUY BLOCKED | observed volatility unavailable")
    samples = number(metrics.get("samples"), MIN_CURVE_SAMPLES, 60)
    volatility = number(metrics.get("volatility"), 0, 1)
    drawdown = number(metrics.get("drawdown"), 0, 1)
    spread = number(scan.get("spread"), 0, 1)
    contenders = number(evidence.get("qualifiedCount"), 1, config.stock_limit)
    if contenders != contenders.to_integral_value() or samples != samples.to_integral_value():
        raise ValueError("BUY BLOCKED | invalid adaptive allocation counts")
    # Absolute score rather than relative rank: one mediocre candidate does
    # not receive a full budget simply because there is no competition.
    strength = (absolute + confidence) / 2
    # Continuous, monotone penalty, based on observed tick returns (not
    # annualised volatility). Short samples receive a further haircut.
    risk_factor = (Decimal(1) / (1 + volatility / Decimal(".003")
                   + drawdown / Decimal(".02") + spread / Decimal(".005")))
    sample_factor = min(Decimal(1), samples / 12)
    multiplier = strength * risk_factor * (Decimal(".5") + sample_factor / 2)
    cash = number(protected_cash)
    equity = number(equity)
    gross_budget = min(equity * config.equity_cap, cash / contenders)
    if config.legacy_cash_limit:
        gross_budget = min(gross_budget, cash * config.weight_pct / 100)
    amount = gross_budget * multiplier / (1 + ROUND_TRIP_COST_ALLOWANCE)
    if requested is not None:
        amount = min(amount, number(requested))
    amount = amount.quantize(CENT, rounding=ROUND_DOWN)
    return {"notionalUsd": float(amount), "strength": float(strength),
            "riskFactor": float(risk_factor), "sampleFactor": float(sample_factor),
            "multiplier": float(multiplier), "grossBudgetUsd": float(gross_budget),
            "observedVolatilityPct": float(volatility * 100),
            "observedDrawdownPct": float(drawdown * 100), "spreadPct": float(spread * 100),
            "qualifiedBudgetCount": int(contenders)}
