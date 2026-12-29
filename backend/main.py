"""TradeBot FastAPI entry point.

V12.2 begins the safe modular migration without changing live behaviour.
The proven V12.1 application remains intact in ``backend.legacy.monolith``
while new services are extracted incrementally behind stable interfaces.

Render command remains:
    uvicorn backend.main:app --host 0.0.0.0 --port $PORT
"""
from backend.legacy.monolith import app

__all__ = ["app"]

# Read-only Telegram crypto alerts run only with explicit environment opt-in.
from backend.config import CRYPTO_ENABLED
from backend.legacy import monolith as _legacy
from backend.v19_stock_crypto_capacity import install_stock_crypto_capacity
install_stock_crypto_capacity(_legacy)
from backend.v19_crypto_telegram_monitor import install_crypto_telegram_worker
if CRYPTO_ENABLED:
    install_crypto_telegram_worker(app, _legacy.trading_client, _legacy.state, _legacy.SQLITE_DB_FILE)


from fastapi import HTTPException, Request
from backend.v19_crypto_telegram_monitor import crypto_monitor_status

@app.get("/v19/telegram-crypto-monitor-status")
def telegram_crypto_monitor_status(request: Request):
    _legacy.verify_api_key(request)
    return crypto_monitor_status(_legacy.SQLITE_DB_FILE)


# Stable Reports endpoints tell the existing dashboard that order entry is disabled.
@app.get("/v19/reports/crypto-buy-again/available")
def reports_crypto_buy_again_available(request: Request):
    _legacy.verify_api_key(request)
    return {"ok": False, "canBuy": False, "availableUsd": None,
            "message": "TradeBot is read-only. Orders are disabled."}


@app.post("/v19/reports/crypto-buy-again")
def reports_crypto_buy_again(request: Request):
    _legacy.verify_api_key(request)
    return {"ok": False, "orderSubmitted": False,
            "message": "TradeBot is read-only. Orders are disabled."}


# XRP post-sale dynamic-dip eligibility. Read-only; NEVER submits buys.
@app.get("/v19/xrp-repeat-cycle-preview")
def xrp_repeat_cycle_preview(request: Request):
    _legacy.verify_api_key(request)
    if not CRYPTO_ENABLED:
        raise HTTPException(403, "Crypto monitoring is disabled.")
    import os
    from alpaca.data.historical import CryptoHistoricalDataClient
    from backend.v19_xrp_repeat_cycle_snapshot import xrp_cycle_preview
    limit = os.getenv("TRADEBOT_XRP_REPEAT_SPEND_USD", "").strip()
    if not limit:
        return {"readOnly": True, "canEnter": False, "action": "HOLD",
                "reason": "per-cycle USD spending limit not configured"}
    data_client = CryptoHistoricalDataClient(_legacy.API_KEY, _legacy.API_SECRET)
    return xrp_cycle_preview(
        _legacy.trading_client, data_client,
        spend_usd=limit,
        pullback_pct=os.getenv("TRADEBOT_XRP_REPEAT_PULLBACK_PCT", "0.5"),
        cooldown_minutes=30,
    )

# Authenticated, read-only proof of automatic sell worker polling.
from backend.v19_crypto_profit_sell_executor import worker_health as crypto_profit_sell_health

@app.get("/v19/crypto-profit-sell-health")
def crypto_profit_sell_health_endpoint(request: Request):
    _legacy.verify_api_key(request)
    return crypto_profit_sell_health(_legacy.SQLITE_DB_FILE)


# Verify both watchlist names against the existing Alpaca account on startup.
# Read-only asset lookup: no orders, no changes to existing mode/credentials.
from backend.v19_two_stock_asset_preflight import check_from_broker as _two_stock_asset_probe

@app.on_event("startup")
def probe_two_stock_assets():
    for symbol in ("TSLA", "SPCX"):
        result = _two_stock_asset_probe(_legacy.trading_client, symbol)
        print(
            "V19 TWO STOCK ALPACA PREFLIGHT | symbol=%s eligible=%s issuer=%s reasons=%s"
            % (
                symbol,
                result["eligible"],
                result.get("brokerName", "unavailable"),
                ",".join(result["reasons"]) or "none",
            ),
            flush=True,
        )

# Read-only manual crypto rebuy preview. Never places orders.
from backend.v19_manual_crypto_rebuy_preview import preview as manual_crypto_rebuy_preview

@app.get("/v19/manual-crypto-rebuy-preview/{symbol}")
def manual_crypto_rebuy_preview_endpoint(symbol: str, request: Request):
    _legacy.verify_api_key(request)
    if not CRYPTO_ENABLED:
        raise HTTPException(403, "Crypto monitoring is disabled.")
    from alpaca.data.historical import CryptoHistoricalDataClient
    data_client = CryptoHistoricalDataClient(_legacy.API_KEY, _legacy.API_SECRET)
    return manual_crypto_rebuy_preview(_legacy.trading_client, data_client, symbol)


@app.get("/v19/manual-crypto-rebuy-scan")
def manual_crypto_rebuy_scan_endpoint(request: Request):
    _legacy.verify_api_key(request)
    if not CRYPTO_ENABLED:
        raise HTTPException(403, "Crypto monitoring is disabled.")
    from alpaca.data.historical import CryptoHistoricalDataClient
    from backend.v19_manual_crypto_rebuy_bulk import scan_all
    data_client = CryptoHistoricalDataClient(_legacy.API_KEY, _legacy.API_SECRET)
    return scan_all(_legacy.trading_client, data_client)


@app.on_event("startup")
def start_stock_broker_audit():
    """Run a read-only check once per service start and log aggregate results."""
    from threading import Thread
    Thread(target=_stock_broker_audit, daemon=True, name="stock-broker-audit").start()


def _stock_broker_audit():
    from backend.stock_broker_state import BrokerStateUnverified, broker_failure_category, stock_account
    from backend.stock_ownership import reconcile_stock_intents

    broker = _legacy.trading_client
    try:
        account = broker.get_account()
        try:
            stock_account(broker)
            account_check = "active"
        except BrokerStateUnverified as exc:
            account_check = str(exc)
        positions = broker.get_all_positions()
        orders = broker.get("/orders", data={"status": "open", "limit": 500})
        if not isinstance(positions, list) or not isinstance(orders, list):
            raise ValueError("malformed broker response")
        equity_positions = [
            position for position in positions
            if getattr(position.asset_class, "value", position.asset_class) == "us_equity"
        ]
        for position in equity_positions:
            qty = float(position.qty)
            value = abs(float(position.market_value))
            classification = ("nonpositive quantity" if qty <= 0 else "sub-cent residue"
                              if value < _legacy.POSITION_DUST_VALUE_USD else "active")
            print(f"STOCK POSITION AUDIT | symbol={position.symbol} qty={position.qty} "
                  f"available={position.qty_available} category={classification}", flush=True)
        sellable_reported = sum(getattr(position, "qty_available", None) is not None for position in equity_positions)
        report = reconcile_stock_intents(_legacy.db_connect, broker, account)
        print(
            f"STOCK BROKER AUDIT | account={account_check} stock_positions={len(equity_positions)} "
            f"sellable_reported={sellable_reported} open_orders={len(orders)} "
            f"open_orders_complete={len(orders) < 500} ledger={report}", flush=True,
        )
        recent = broker.get("/account/activities", data={"activity_types": "FILL", "page_size": 1})
        visible = isinstance(recent, list) and bool(recent) and all(
            isinstance(row, dict) and row.get("activity_type") == "FILL" and row.get("order_id") and row.get("id")
            for row in recent)
        print(f"STOCK FILL VISIBILITY | observed={bool(visible)}", flush=True)
    except BrokerStateUnverified as exc:
        print(f"STOCK BROKER AUDIT | {exc}", flush=True)
    except Exception as exc:
        print(f"STOCK BROKER AUDIT | unverified ({broker_failure_category(exc)})", flush=True)


# Smart Portfolio settings: authenticated, non-order configuration only. The
# feature must be explicitly enabled on the service before the UI can change it.
from backend.smart_portfolio import POOL_SYMBOLS, save_pool_settings
from threading import Lock
from fastapi import Body

_pool_settings_lock = Lock()


def _smart_portfolio_settings_payload():
    pool = _legacy.SMART_PORTFOLIO
    if pool is None:
        return {"enabled": False, "executionEnabled": False, "weightPct": 2, "maxWeightPct": 100,
                "stockLimit": 5, "profitTargetPct": 2, "symbols": sorted(POOL_SYMBOLS)}
    return {**pool.payload(), "executionEnabled": bool(_legacy.LIVE_STOCK_TRIAL and _legacy.bot_enabled
            and not _legacy.emergency_stop and not _legacy.TRADEBOT_STOCK_BUYS_PAUSED)}


@app.get("/v19/smart-portfolio/settings")
def smart_portfolio_settings(request: Request):
    _legacy.verify_api_key(request)
    return _smart_portfolio_settings_payload()


@app.post("/v19/smart-portfolio/settings")
def update_smart_portfolio_settings(request: Request, payload: dict = Body(...)):
    _legacy.verify_api_key(request)
    with _pool_settings_lock:
        pool = _legacy.SMART_PORTFOLIO
        if pool is None:
            raise HTTPException(409, "Smart Portfolio execution is not enabled on this service")
        try:
            _legacy.SMART_PORTFOLIO = save_pool_settings(pool, payload)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        except OSError:
            raise HTTPException(503, "Unable to persist Smart Portfolio settings") from None
        updated = _smart_portfolio_settings_payload()
        print("SMART PORTFOLIO SETTINGS | stocks=%s weight_pct=%s equity_cap_pct=%s adaptive=%s legacy_cash_limit=%s" %
              (",".join(updated["symbols"]), updated["weightPct"], updated["equityCapPct"],
               updated["adaptiveAllocation"], updated["legacyCashLimit"]), flush=True)
        return updated


@app.on_event("startup")
def log_smart_portfolio_mode():
    settings = _smart_portfolio_settings_payload()
    if settings["enabled"]:
        print("V21 ADAPTIVE ALLOCATION | enabled=%s equity_cap_pct=%s legacy_cash_limit=%s" %
              (settings["adaptiveAllocation"], settings["equityCapPct"], settings["legacyCashLimit"]), flush=True)
        print("SMART PORTFOLIO LIVE CONFIG | stock_limit=%s weight_pct=%s equity_cap_pct=%s execution_enabled=%s" %
              (settings["stockLimit"], settings["weightPct"], settings["equityCapPct"],
               settings["executionEnabled"]), flush=True)

# V20 radar remains a read-only data worker; only the existing stock engine may submit orders.
from backend.v20_market_intelligence import MarketRadar as _MarketRadar
_v20_radar = _MarketRadar(_legacy.API_KEY, _legacy.API_SECRET, _legacy.PAPER, entry_scope=_legacy.v22_market_scope)
_legacy._v20_radar_snapshot = _v20_radar.snapshot

@app.on_event("startup")
def start_market_intelligence():
    import os
    if os.getenv("TRADEBOT_V20_RADAR_ENABLED", "true").lower() in ("1", "true", "yes", "on"):
        _v20_radar.start()

@app.on_event("shutdown")
def stop_market_intelligence():
    _v20_radar.stop.set()

@app.get("/v20/market-intelligence")
def market_intelligence(request: Request):
    _legacy.verify_api_key(request)
    result = _v20_radar.snapshot()
    batch = _legacy.v22_current_entry_batch()
    admitted = set(batch[1]) if batch is not None else set()
    settings = _smart_portfolio_settings_payload()
    import os
    enabled = bool(settings.get("executionEnabled") and settings.get("symbols") and not _legacy.manual_override
        and os.getenv("TRADEBOT_V20_RADAR_AUTO_ENTRY_ENABLED", "true").lower() in ("1", "true", "yes", "on")
        and not (_legacy.TRADEBOT_TWO_STOCK_MODE and not _legacy.TRADEBOT_PERFORMANCE_UNIVERSE_MODE))
    return {**result, "automaticEntryEnabled": enabled,
            "entryScanSymbols": list(batch[1]) if batch is not None else [],
            "entryComparisonReady": batch is not None,
            "entryRows": [{**row, "entryStatus": "ENTRY_EVALUATION" if enabled and row["symbol"] in admitted else "RESEARCH_ONLY"}
                          for row in result.get("entryRows", [])],
            "rows": [{**row, "entryStatus": "ENTRY_EVALUATION" if enabled and row["symbol"] in admitted else "RESEARCH_ONLY"}
                     for row in result.get("rows", [])]}

# Read-only, authenticated, cache-only balances and inventory. This HTTP
# request does not touch the broker, scanner, ownership ledger or database.
@app.get("/v21/dashboard-snapshot")
def live_dashboard_snapshot(request: Request):
    _legacy.verify_api_key(request)
    from fastapi.responses import JSONResponse
    with _legacy._STATUS_LOCK:
        snapshot = _legacy._dashboard_pool_cash_snapshot
        score_cache = dict(_legacy._dashboard_entry_scores)
        exit_cache = dict(_legacy._dashboard_exit_evidence)
        health_cache = dict(_legacy._stock_health_cache)
        health_settings = dict(_legacy.STOCK_HEALTH_EXIT_SETTINGS)
        market = _legacy._dashboard_market_snapshot
        execution_enabled = bool(_legacy.LIVE_STOCK_TRIAL and _legacy.bot_enabled and not _legacy.emergency_stop)
        enabled = _legacy.SMART_PORTFOLIO is not None
    from backend.position_entry_score import with_entry_scores
    from time import monotonic
    snapshot = with_entry_scores(snapshot, score_cache, monotonic())
    from backend.stock_exit_display import with_stock_exit_displays
    snapshot = with_stock_exit_displays(snapshot, exit_cache, market=market, execution_enabled=execution_enabled,
        health_cache=health_cache, health_settings=health_settings if enabled and _legacy.LIVE_STOCK_TRIAL else None)
    return JSONResponse({"enabled": enabled, "snapshot": snapshot if enabled else None},
                        headers={"Cache-Control": "no-store"})
