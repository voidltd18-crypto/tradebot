"""Conservative technical deterioration signal for bot-owned stock exits.

No broker or database calls. All signals require verified completed regular-
session bars, a benchmark and fresh quotes. Sparse minute observations may
only be used when independently corroborated by genuine native 5-minute
aggregates for every required window. No claim to predict recovery.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR, InvalidOperation
from math import isfinite
from statistics import median
from zoneinfo import ZoneInfo

UTC = timezone.utc
NY = ZoneInfo("America/New_York")
HEALTH_QUOTE_MAX_AGE = 75
HEALTH_BAR_MAX_AGE = 420
HEALTH_WINDOWS = 7
HEALTH_SPREAD_LIMIT = .005
RELATIVE_WEAKNESS_PCT = .75
VOLUME_MULTIPLIER = 1.25
HEALTH_EXIT_REASON = "SMART PORTFOLIO CONFIRMED DETERIORATION"
EMERGENCY_EXIT_REASON = "SMART PORTFOLIO PROTECTIVE LOSS TRIGGER"


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        n = float(value)
        return n if isfinite(n) and n > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _stamp(value):
    try:
        t = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return t.astimezone(UTC) if t.utcoffset() is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def _get(bar, field):
    return bar.get(field) if isinstance(bar, dict) else getattr(bar, field, None)


def fresh_quote(quote, now):
    if not isinstance(quote, dict):
        return None
    bid, ask = _number(quote.get("bid")), _number(quote.get("ask"))
    stamp = _stamp(quote.get("timestamp"))
    if bid is None or ask is None or bid > ask or stamp is None:
        return None
    if not 0 <= (now - stamp).total_seconds() <= HEALTH_QUOTE_MAX_AGE:
        return None
    if stamp.astimezone(NY).date() != now.astimezone(NY).date():
        return None
    if (ask - bid) / ((ask + bid) / 2) > HEALTH_SPREAD_LIMIT:
        return None
    return bid, ask


def _complete_windows(bars, now, *, sparse=False):
    """Aggregate valid observed minutes; normal path requires all five.

    The sparse path is never an independent health signal: the caller must
    match every aggregate against a native five-minute candle.
    """
    if not isinstance(bars, (tuple, list)):
        return {}
    minute_rows = {}
    session_date = now.astimezone(NY).date()
    for bar in bars:
        stamp = _stamp(_get(bar, "timestamp"))
        if not stamp or stamp.second or stamp.microsecond:
            if sparse:
                return {}
            continue
        local = stamp.astimezone(NY)
        if local.date() != session_date or not (9 * 60 + 30 <= local.hour * 60 + local.minute < 16 * 60):
            continue
        if stamp + timedelta(minutes=1, seconds=15) > now:
            continue
        values = tuple(_number(_get(bar, key)) for key in ("open", "high", "low", "close", "volume"))
        if any(value is None for value in values):
            if sparse:
                return {}
            continue
        o, h, l, c, v = values
        if not l <= min(o, c) <= max(o, c) <= h:
            if sparse:
                return {}
            continue
        if stamp in minute_rows and minute_rows[stamp] != values:
            return {}
        minute_rows[stamp] = values
    windows = {}
    starts = sorted({stamp.replace(minute=stamp.minute - stamp.minute % 5) for stamp in minute_rows})
    for stamp in starts:
        rows = [minute_rows.get(stamp + timedelta(minutes=i)) for i in range(5)]
        if sparse:
            rows = [row for row in rows if row is not None]
            if not rows or stamp + timedelta(minutes=5, seconds=15) > now:
                continue
        elif any(row is None for row in rows):
            continue
        windows[stamp] = {"open": rows[0][0], "high": max(row[1] for row in rows),
                          "low": min(row[2] for row in rows), "close": rows[-1][3],
                          "volume": sum(row[4] for row in rows)}
    return windows


def _native_windows(bars, now):
    """Validate provider-native 5-minute candles; reject malformed duplicates."""
    if not isinstance(bars, (tuple, list)):
        return {}
    windows = {}
    for bar in bars:
        stamp = _stamp(_get(bar, "timestamp"))
        if not stamp or stamp.second or stamp.microsecond or stamp.minute % 5:
            return {}
        local = stamp.astimezone(NY)
        if local.date() != now.astimezone(NY).date() or not (570 <= local.hour*60 + local.minute < 960):
            continue
        if stamp + timedelta(minutes=5, seconds=15) > now:
            continue
        values = tuple(_number(_get(bar, k)) for k in ("open","high","low","close","volume"))
        if any(v is None for v in values):
            return {}
        o,h,l,c,v = values
        if not l <= min(o,c) <= max(o,c) <= h:
            return {}
        row = dict(zip(("open","high","low","close","volume"), values))
        if stamp in windows and windows[stamp] != row:
            return {}
        windows[stamp] = row
    return windows


def _corroborated_native(minutes, native, keys, now):
    # Native bars may span minutes without eligible trades. Match each full
    # provider aggregate against the actual observed minute OHLCV, not a
    # synthetic forward-fill. Missing entire windows or any disagreement fail.
    observed = _complete_windows(minutes, now, sparse=True)
    provider = _native_windows(native, now)
    if any(k not in observed or k not in provider or observed[k] != provider[k] for k in keys):
        return {}
    return provider


def technical_health(bars, benchmark, now=None, *, native_bars=None, native_benchmark=None):
    now = now or datetime.now(UTC)
    result = {"state": "UNVERIFIED", "reason": "Waiting for seven complete five-minute stock and benchmark windows.",
              "confirmed": False, "barAt": None, "support": None, "close": None, "signals": []}
    stock, market = _complete_windows(bars, now), _complete_windows(benchmark, now)
    # Anchor to latest completed window; never retreat to older data.
    latest = (now - timedelta(seconds=15)).replace(second=0, microsecond=0)
    latest = latest.replace(minute=latest.minute - latest.minute % 5) - timedelta(minutes=5)
    keys = [latest - timedelta(minutes=5 * i) for i in reversed(range(HEALTH_WINDOWS))]
    missing_stock = [k.isoformat() for k in keys if k not in stock]
    missing_benchmark = [k.isoformat() for k in keys if k not in market]
    source = "complete_minute_windows"
    if missing_stock or missing_benchmark:
        result.update({"missingStockWindows": missing_stock, "missingBenchmarkWindows": missing_benchmark})
        if native_bars is None or native_benchmark is None:
            return result
        stock = _corroborated_native(bars, native_bars, keys, now)
        market = _corroborated_native(benchmark, native_benchmark, keys, now)
        if not stock or not market:
            result["reason"] = "Native five-minute candles unavailable or do not match the observed minute data."
            return result
        source = "corroborated_native_5min"
    if not 0 <= (now - (latest + timedelta(minutes=5))).total_seconds() <= HEALTH_BAR_MAX_AGE:
        return result
    s = [stock[k] for k in keys]
    m = [market[k] for k in keys]
    baseline, checks = s[:-2], s[-2:]
    support = min(row["low"] for row in baseline)
    volume = median(row["volume"] for row in baseline)
    relative = [(checks[i]["close"] / baseline[0]["close"] - m[i + 5]["close"] / m[0]["close"]) * 100
                for i in range(2)]
    trend = (all(row["close"] < support for row in checks)
             and checks[1]["close"] < checks[0]["close"]
             and checks[1]["high"] < checks[0]["high"] < baseline[-1]["high"])
    weakness = all(r <= -RELATIVE_WEAKNESS_PCT for r in relative)
    selling_volume = all(row["close"] < row["open"] and row["volume"] >= volume * VOLUME_MULTIPLIER
                         for row in checks)
    signals = [name for flag, name in [(trend, "Two consecutive lower closes below support"),
                                      (weakness, "Persistent weakness versus SPY"),
                                      (selling_volume, "Elevated volume on both declining candles")] if flag]
    confirmed = trend and weakness and selling_volume
    return {"state": "DETERIORATION CONFIRMED" if confirmed else "WEAKENING" if signals else "NO CONFIRMED DETERIORATION",
            "reason": "; ".join(signals) if signals else "No sustained technical breakdown detected.",
            "confirmed": confirmed, "source": source, "missingStockWindows": missing_stock,
            "missingBenchmarkWindows": missing_benchmark, "barAt": (latest + timedelta(minutes=5)).isoformat(),
            "support": support, "close": s[-1]["close"], "signals": signals,
            "firstCheckAt": keys[-2].isoformat()}


def loss_exit_signal(*, symbol, entry, quote, health, emergency_pct=None, now=None):
    now = now or datetime.now(UTC)
    entry = _number(entry)
    prices = fresh_quote(quote, now)
    if not entry or not prices:
        return {"eligible": False, "reason": "Waiting for fresh, narrow-spread bid and ask."}
    bid, ask = prices
    if ask >= entry:
        return {"eligible": False, "reason": "Current ask is not below broker entry; profit policy remains active."}
    # Separate fixed trigger only when explicitly configured. It is a trigger,
    # not a guaranteed maximum loss, and does not bypass broker verification.
    if emergency_pct in (3, 5, 8) and ask <= entry * (1 - emergency_pct / 100):
        return {"eligible": True, "reason": EMERGENCY_EXIT_REASON, "bid": bid}
    bar_at = _stamp((health or {}).get("barAt"))
    support = _number((health or {}).get("support"))
    last_close = _number((health or {}).get("close"))
    if (not health or health.get("confirmed") is not True or not bar_at or
            not 0 <= (now - bar_at).total_seconds() <= HEALTH_BAR_MAX_AGE or
            bar_at.astimezone(NY).date() != now.astimezone(NY).date() or not support or not last_close):
        return {"eligible": False, "reason": "No fresh confirmed technical breakdown."}
    if ask >= support or ask > last_close * 1.002:
        return {"eligible": False, "reason": "Price rebounded from breakdown; hold and reassess."}
    return {"eligible": True, "reason": HEALTH_EXIT_REASON, "bid": bid}


def loss_limit_price(bid):
    """At current bid or better; a limit exit might remain unfilled."""
    try:
        p = Decimal(str(bid))
        if not p.is_finite() or p <= 0:
            return None
        tick = Decimal(".01") if p >= 1 else Decimal(".0001")
        limit = p.quantize(tick, rounding=ROUND_FLOOR)
        return limit if limit > 0 else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def health_exit_settings(mode):
    """Fail closed on every unknown/missing setting."""
    choices = {"confirmed": None, "confirmed_stop_3": 3, "confirmed_stop_5": 5, "confirmed_stop_8": 8}
    return {"enabled": mode in choices, "emergencyPct": choices.get(mode)}


def after_verified_buy(health, filled_at):
    """Never authorize a breakdown observed before completion of our purchase."""
    if not isinstance(health, dict):
        return False
    first = _stamp(health.get("firstCheckAt"))
    fill = _stamp(filled_at)
    return bool(first and fill and first >= fill)
