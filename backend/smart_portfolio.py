"""Opt-in Smart Portfolio guardrails for the original stock engine.

This module never submits orders. The existing order, ownership and exit paths
remain authoritative. The sole purpose is bounded multi-position admission and
cash sizing using verified broker state. Disabled by default.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN
import json
import os
from pathlib import Path

from backend.stock_broker_state import stock_account, verify_entry_slot

LEGACY_POOL_SYMBOLS = frozenset(("META", "AMZN", "GOOGL", "NVDA", "AMD"))
POOL_SYMBOLS = LEGACY_POOL_SYMBOLS | frozenset(("AAPL", "AVGO", "MARA", "SPCX", "TSLA"))
DEFAULT_WEIGHT_PCT = Decimal("2")
MAX_WEIGHT_PCT = Decimal("100")
CENT = Decimal("0.01")


@dataclass(frozen=True)
class PoolConfig:
    stock_limit: int = 5
    weight_pct: Decimal = DEFAULT_WEIGHT_PCT
    equity_cap: Decimal = Decimal("0.005")
    symbols: frozenset = POOL_SYMBOLS
    adaptive: bool = False
    legacy_cash_limit: bool = True

    def __post_init__(self):
        if type(self.stock_limit) is not int or self.stock_limit != 5:
            raise ValueError("Smart Portfolio has a five-stock maximum including existing holdings")
        weight = _number(self.weight_pct)
        if not Decimal("0.5") <= weight <= MAX_WEIGHT_PCT or weight % Decimal("0.5"):
            raise ValueError("Live allocation must be 0.5% to 100% in increments of 0.5%")
        cap = _number(self.equity_cap)
        if type(self.adaptive) is not bool or type(self.legacy_cash_limit) is not bool:
            raise ValueError("Invalid adaptive allocation settings")
        from backend.stock_buy_risk import valid_equity_fraction
        if not valid_equity_fraction(cap, configurable=self.adaptive and not self.legacy_cash_limit):
            raise ValueError("Unapproved Smart Portfolio equity cap")
        object.__setattr__(self, "equity_cap", cap)
        if not isinstance(self.symbols, frozenset) or not self.symbols <= POOL_SYMBOLS:
            raise ValueError("Unapproved Smart Portfolio symbols")
        object.__setattr__(self, "weight_pct", weight)

    def payload(self):
        return {"enabled": True, "stockLimit": self.stock_limit,
                "weightPct": float(self.weight_pct), "maxWeightPct": float(MAX_WEIGHT_PCT),
                "equityCapPct": float(self.equity_cap * 100),
                "symbols": sorted(self.symbols), "profitTargetPct": 2,
                "adaptiveAllocation": self.adaptive, "legacyCashLimit": self.legacy_cash_limit,
                "maxEquityCapPct": 100 if self.adaptive else float(self.equity_cap * 100)}


def load_pool_config(environ=None):
    env = os.environ if environ is None else environ
    if env.get("TRADEBOT_SMART_PORTFOLIO_ENABLED", "").strip().lower() != "true":
        return None
    # A malformed opt-in configuration must never start an unconstrained pool.
    config = PoolConfig(int(env.get("TRADEBOT_SMART_PORTFOLIO_STOCK_LIMIT", "5")),
                        equity_cap=Decimal(env.get("TRADEBOT_SMART_PORTFOLIO_EQUITY_CAP", "0.005")),
                        adaptive=True)
    if environ is not None and "TRADEBOT_SMART_PORTFOLIO_SETTINGS_FILE" not in env:
        return config
    path = pool_settings_path(env)
    try:
        with path.open(encoding="utf-8") as source:
            saved = json.load(source)
        if isinstance(saved, dict) and "version" not in saved:
            symbols = saved.get("symbols")
            if isinstance(symbols, list) and sorted(symbols, key=str) == sorted(LEGACY_POOL_SYMBOLS):
                saved = {**saved, "symbols": sorted(POOL_SYMBOLS)}
        return config_from_settings(config, saved)
    except FileNotFoundError:
        return config
    except Exception:
        # Corrupt saved live settings must not revert to an active default pool.
        print("SMART PORTFOLIO SETTINGS UNVERIFIED | new pool buys blocked", flush=True)
        return replace(config, symbols=frozenset())


def pool_settings_path(environ=None):
    env = os.environ if environ is None else environ
    return Path(env.get("TRADEBOT_SMART_PORTFOLIO_SETTINGS_FILE", "/var/data/smart_portfolio_settings.json"))


def config_from_settings(config, payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("symbols"), list):
        raise ValueError("Invalid Smart Portfolio settings")
    symbols = payload["symbols"]
    if any(not isinstance(symbol, str) or symbol not in POOL_SYMBOLS for symbol in symbols):
        raise ValueError("Only approved Smart Portfolio symbols may be selected")
    updated = replace(config, weight_pct=_number(payload.get("weightPct")), symbols=frozenset(symbols))
    if "equityCapPct" in payload:
        if not config.adaptive:
            raise ValueError("Adaptive allocation is not enabled")
        pct = _number(payload["equityCapPct"])
        updated = replace(updated, equity_cap=pct / 100, legacy_cash_limit=False)
    return updated


def save_pool_settings(config, payload, path=None):
    updated = config_from_settings(config, payload)
    path = pool_settings_path() if path is None else Path(path)
    # Existing persistent disk is required; do not create an ephemeral fallback.
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = handle.name
        saved = {"version": 2 if not updated.legacy_cash_limit else 1,
                 "weightPct": float(updated.weight_pct), "symbols": sorted(updated.symbols)}
        if not updated.legacy_cash_limit:
            saved["equityCapPct"] = float(updated.equity_cap * 100)
        json.dump(saved, handle)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return updated


def _number(value):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Smart Portfolio: invalid financial input") from None
    if not result.is_finite() or result < 0:
        raise ValueError("Smart Portfolio: invalid financial input")
    return result


def verified_vault_reserve(path, usd_to_gbp):
    """Read the protected balance without legacy fallback/reseed side effects."""
    with open(path, encoding="utf-8") as source:
        state = json.load(source)
    if not isinstance(state, dict) or type(state.get("enabled")) is not bool:
        raise ValueError("Smart Portfolio: profit vault state unverified")
    banked = _number(state["bankedProfitGbp"])
    if not state["enabled"]:
        # A disabled vault with a positive recorded balance is ambiguous.
        if banked:
            raise ValueError("Smart Portfolio: disabled vault has protected balance")
        return Decimal(0)
    rate = _number(usd_to_gbp)
    if rate <= 0:
        raise ValueError("Smart Portfolio: currency conversion unavailable")
    return banked / rate


def protected_pool_cash(account, reserve, buffer):
    """Never allocate borrowed money or spend any protected cash."""
    cash, bp, equity, reserve, buffer = (
        _number(value) for value in (account.cash, account.buying_power, account.equity, reserve, buffer)
    )
    return max(Decimal(0), min(cash - reserve, bp, equity - reserve) - buffer)


def pool_target_notional(available, requested=None, *, weight_pct=DEFAULT_WEIGHT_PCT):
    weight = _number(weight_pct)
    if not Decimal("0.5") <= weight <= MAX_WEIGHT_PCT or weight % Decimal("0.5"):
        raise ValueError("Smart Portfolio allocation outside approved range")
    cap = _number(available) * weight / 100
    if requested is not None:
        cap = min(cap, _number(requested))
    return float(cap.quantize(CENT, rounding=ROUND_DOWN))


def pool_capacity(broker, config, min_notional):
    """All nonzero stock positions, even manual and dust, consume stock slots.

    In-flight buys always block additional entries: positions may coexist,
    but purchase submission remains sequential and no leverage is introduced.
    """
    limit = config.stock_limit
    payload = {
        "enabled": True, "smartPortfolioEnabled": True, "poolTargetWeightPct": float(config.weight_pct), "poolEquityCapPct": float(config.equity_cap * 100),
        "poolSymbols": sorted(config.symbols), "poolMaxNewOrdersPerCycle": 1,
        "configuredMaxPositions": limit + 1, "effectiveMaxPositions": limit + 1,
        "hardSafetyCap": limit + 1, "stockPositionLimit": limit,
        "cryptoPositionBucketLimit": 1, "structuralAvailableSlots": 0,
        "availableSlots": 0, "affordableNewPositions": 0,
        "targetPositionValuePct": float(config.weight_pct / 100),
        "maxPositionValuePct": float(config.weight_pct / 100),
    }
    try:
        account = stock_account(broker)
        minimum = _number(min_notional)
        cash = min(_number(account.cash), _number(account.buying_power))
        positions = broker.get_all_positions()
        if minimum <= 0 or not isinstance(positions, list):
            raise ValueError("invalid broker capacity data")
        stocks, cryptos = set(), set()
        seen = set()
        for position in positions:
            symbol = position.symbol
            kind = getattr(position.asset_class, "value", position.asset_class)
            qty = _number(position.qty)
            if not isinstance(symbol, str) or not symbol or symbol in seen:
                raise ValueError("invalid or duplicate position")
            seen.add(symbol)
            if kind not in ("us_equity", "crypto"):
                raise ValueError("unknown asset class")
            if qty > 0:
                (stocks if kind == "us_equity" else cryptos).add(symbol)
        structural = max(0, limit - len(stocks))
        affordable = min(structural, int(cash // minimum))
        free = affordable if verify_entry_slot(broker) else 0
        payload.update(openStockPositions=len(stocks), openCryptoPositions=len(cryptos),
                       openPositions=len(stocks) + len(cryptos),
                       structuralAvailableSlots=structural, affordableNewPositions=affordable,
                       availableSlots=free, buyingPowerUsd=float(_number(account.buying_power)),
                       capitalUsd=float(_number(account.equity)),
                       targetPositionNotionalUsd=pool_target_notional(cash, weight_pct=config.weight_pct),
                       reason="Smart Portfolio: all existing stocks count; one pending buy blocks new entries.")
    except Exception:
        payload["reason"] = "Smart Portfolio: broker state or capacity unverified"
    return payload


def verify_pool_entry_asset_and_session(broker, symbol, config, *, market_admitted=False):
    if symbol not in config.symbols and (market_admitted is not True or not config.symbols):
        raise ValueError("BUY BLOCKED | outside Smart Portfolio pool and fresh V20 admission")
    asset = broker.get_asset(symbol)
    if (getattr(asset.asset_class, "value", asset.asset_class) != "us_equity"
            or getattr(asset.status, "value", asset.status) != "active"
            or asset.tradable is not True or asset.fractionable is not True):
        raise ValueError("BUY BLOCKED | asset not verified as active fractional US equity")
    if market_admitted:
        from backend.v20_entry_admission import verify_discovery_asset
        if getattr(asset, "symbol", None) != symbol:
            raise ValueError("BUY BLOCKED | V20 broker asset symbol mismatch")
        verify_discovery_asset(asset)
    if broker.get_clock().is_open is not True:
        raise ValueError("BUY BLOCKED | broker regular market session closed")


def _optional_financial(value, *, positive=False, nonnegative=False):
    """Nullable presentation field: never substitute zero for missing broker data."""
    try:
        n = Decimal(str(value))
        if not n.is_finite() or (positive and n <= 0) or (nonnegative and n < 0):
            return None
        return float(n)
    except (InvalidOperation, TypeError, ValueError, OverflowError):
        return None


def _dashboard_position_detail(position, symbol, kind, qty):
    entry = _optional_financial(getattr(position, "avg_entry_price", None), positive=True)
    mark = _optional_financial(getattr(position, "current_price", None), positive=True)
    value = _optional_financial(getattr(position, "market_value", None), nonnegative=True)
    pnl = _optional_financial(getattr(position, "unrealized_pl", None))
    pnl_fraction = _optional_financial(getattr(position, "unrealized_plpc", None))
    if mark is None and value is not None:
        mark = value / float(qty)
    if value is None and mark is not None:
        value = mark * float(qty)
    if pnl is None and entry is not None and value is not None:
        pnl = value - entry * float(qty)
    pct = pnl_fraction * 100 if pnl_fraction is not None else (
        pnl / (entry * float(qty)) * 100 if pnl is not None and entry is not None else None)
    return {"symbol": symbol, "assetClass": kind, "qty": float(qty), "entry": entry,
            "price": mark, "marketValue": value, "pnl": pnl, "pnlPct": pct,
            "liveBrokerSnapshot": True}


def read_pool_dashboard_snapshot(broker, config, minimum_order, available_cash, fx_rate, *, cash_details=None):
    """Independent, read-only broker account/positions snapshot for the dashboard.

    Start timestamp reflects the oldest read. No per-symbol quote requests,
    ownership queries, research calculations or trading state mutations.
    """
    timestamp = datetime.now(timezone.utc).isoformat()
    def unavailable(reason):
        return {"ok": False, "checkedAt": timestamp, "reason": reason}
    try:
        account = stock_account(broker)
        equity, raw_cash, buying_power = (_number(v) for v in (account.equity, account.cash, account.buying_power))
    except Exception:
        return unavailable("Broker account unavailable")
    try:
        rate = _number(fx_rate())
        rate = float(rate) if rate > 0 else None
    except Exception:
        rate = None
    try:
        reserve = buffer = None
        if cash_details is None:
            cash = _number(available_cash(account))
        else:
            details = cash_details(account, rate)
            cash, reserve, buffer = (_number(details[k]) for k in ("available", "reserve", "buffer"))
        ceiling = min(raw_cash, buying_power, equity)
        if cash > ceiling:
            raise ValueError("Protected cash above account ceiling")
        minimum = _number(minimum_order)
        if minimum <= 0:
            raise ValueError("Invalid minimum order")
        cash = cash.quantize(CENT, rounding=ROUND_DOWN)
    except Exception:
        return unavailable("Protected cash could not be verified")
    try:
        raw_positions = broker.get_all_positions()
        if not isinstance(raw_positions, list):
            raise ValueError("Invalid broker position response")
        seen, positions, position_details = set(), [], []
        for position in raw_positions:
            symbol = position.symbol
            kind = getattr(position.asset_class, "value", position.asset_class)
            qty = _number(position.qty)
            if not isinstance(symbol, str) or not symbol.strip() or symbol in seen or kind not in ("us_equity", "crypto"):
                raise ValueError("Invalid broker position")
            seen.add(symbol)
            if qty > 0:
                positions.append({"symbol": symbol, "assetClass": kind})
                position_details.append(_dashboard_position_detail(position, symbol, kind, qty))
        stock_count = sum(p["assetClass"] == "us_equity" for p in positions)
    except Exception:
        return unavailable("Broker stock positions could not be verified")
    try:
        slots = min(max(0, config.stock_limit - stock_count), int(cash // minimum)) if verify_entry_slot(broker) else 0
    except Exception:
        slots = None
    last_equity = _optional_financial(getattr(account, "last_equity", None), nonnegative=True)
    account_payload = {"equity": float(equity), "cash": float(raw_cash), "buyingPower": float(buying_power),
                       "pnlDay": float(equity) - last_equity if last_equity is not None else None}
    return {"ok": True, "checkedAt": timestamp, "completedAt": datetime.now(timezone.utc).isoformat(),
            "availableUsd": float(cash), "usdToGbp": rate, "account": account_payload,
            "vaultReserveUsd": float(reserve) if reserve is not None else None,
            "cashBufferUsd": float(buffer) if buffer is not None else None,
            "tradingCapitalUsd": float(max(Decimal(0), equity - reserve)) if reserve is not None else None,
            "positions": positions, "positionDetails": position_details, "openStockPositions": stock_count,
            "stockLimit": config.stock_limit, "availableSlots": slots}
