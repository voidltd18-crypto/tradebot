import ast
from datetime import UTC, datetime, timedelta
import json
import math
import os
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

from backend.stock_broker_state import STOCK_QUOTE_MAX_AGE_SECONDS
from backend.stock_buy_risk import ROUND_TRIP_COST_ALLOWANCE, cap_stock_buy_notional


def preview_fixture():
    source = Path(__file__).resolve().parents[1] / "backend/legacy/monolith.py"
    names = {
        "calculate_confidence", "sniper_passes", "pick_money_mode_stocks",
        "v17_live_entry_gate_pipeline", "_stock_gate_audit", "build_v16_portfolio_plan",
        "portfolio_quote_is_current", "_portfolio_without_current_allocations", "_cached_pool_portfolio_status", "api_v16_portfolio_status",
    }
    nodes = [node for node in ast.parse(source.read_text()).body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    for node in nodes:
        node.decorator_list = []
    scope = dict(globals(), Request=object, verify_api_key=lambda request: None)
    scope.update(
        get_account=lambda: SimpleNamespace(equity=740.28, cash=740.28, buying_power=740.28),
        CASH_BUFFER=.50, ai_position_capacity_payload=lambda: {"structuralAvailableSlots": 1},
        allowed_new_position_count=lambda: 1, PDT_AWARE_MODE_ENABLED=False,
        AI_PORTFOLIO_MAX_ORDERS_PER_CYCLE=1, _v16_prepare_real_market_factors=lambda rows: rows,
        _v16_calibrated_score_profiles=lambda rows: [{"raw": .8, "calibrated": .8} for _ in rows],
        _v16_effective_minimum_score=lambda rows, manual: (.5, "BASE"),
        _v16_factor_breakdown=lambda scan: {}, can_buy_symbol=lambda symbol: (True, ""),
        V16_AUTO_MIN_ENTRY_QUALITY=.1, AI_RISK_ENGINE_ENABLED=False, _first_dibs_symbol=lambda: None,
        V17_SINGLE_FULL_BUY_MODE=True, FULL_BUY_WHEN_ONE_POSITION=True, FULL_BUY_CASH_BUFFER=2,
        MIN_ORDER_NOTIONAL=1, stock_buy_stop_distance_pct=lambda symbol: 10,
        money_gbp=lambda usd: usd * .8, AI_PORTFOLIO_MANAGER_ENABLED=True,
        AI_PORTFOLIO_MIN_SCORE=.5, AI_PORTFOLIO_ADAPTIVE_SCORE_FLOOR=.5,
        AI_PORTFOLIO_MANAGER_VERSION="fixture", _v16_save_portfolio_plan=lambda plan: None,
        _prioritize_first_dibs_rows=lambda scans: scans,
        symbol_reputation_allows_live_buy=lambda symbol: (True, "", {}),
        a_plus_gate=lambda scan: (True, ""),
        v17_v2_trade_gate_with_cold_start=lambda scan, log_decision: (True, {}),
        SNIPER_MODE_ENABLED=True, SNIPER_MIN_CONFIDENCE=.58, SNIPER_MIN_QUALITY=.026,
        SNIPER_MAX_SPREAD=.01, SNIPER_MIN_MOMENTUM=-.003, SNIPER_MIN_PULLBACK=.001,
        SNIPER_MAX_PULLBACK=.04, PREFER_SPREAD_UNDER=.005, MAX_SPREAD=.01,
        memory_multiplier=lambda symbol: 1, get_all_positions=lambda: [], CHECK_INTERVAL=30,
        _v16_load_portfolio_plan=lambda: {}, latest_scans=[],
        _STATUS_LOCK=threading.RLock(), _stock_scan_snapshot=None, _dashboard_pool_cash_snapshot=None,
    )
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec"), scope)
    return scope


def test_preview_uses_real_entry_and_planner_code(capsys):
    scope = preview_fixture()
    quote_time = datetime.now(UTC).isoformat()
    scan = dict(symbol="AAPL", confidence=.9, quality_score=.12, spread=.0015,
                short_momentum=.01, pullback=.01, ready_to_buy=True, quoteTimestamp=quote_time)
    scope["latest_scans"] = [scan]
    plan = scope["api_v16_portfolio_status"](None)
    assert plan["status"] == "READY"
    row, = plan["allocations"]
    assert row["symbol"] == "AAPL"
    assert row["quoteTimestamp"] == quote_time
    assert row["spread"] == .0015
    assert row["notionalUsd"] == 3.69
    assert row["estimatedCostUsd"] == .0111
    assert row["plannedLossUsd"] <= 740.28 * .005

    scan["short_momentum"] = -.01
    plan = scope["api_v16_portfolio_status"](None)
    assert plan["allocations"] == []
    rejection, = plan["entryGateAudit"]["decisions"]
    assert rejection["stage"] == "sniper_gate"
    assert "momentum too weak" in rejection["reason"]
    assert rejection["quoteTimestamp"] == quote_time
    output = capsys.readouterr().out
    assert "reasons=sniper_gate:1" in output
    assert "rejected_samples=AAPL:sniper_gate" in output


def test_stale_cached_preview_is_hidden():
    scope = preview_fixture()
    timestamp = (datetime.now(UTC) - timedelta(seconds=301)).isoformat()
    scope["_v16_load_portfolio_plan"] = lambda: {
        "status": "READY", "createdAt": datetime.now(UTC).isoformat(),
        "allocations": [{"quoteTimestamp": timestamp}], "deployableUsd": 35.93,
    }
    plan = scope["api_v16_portfolio_status"](None)
    assert plan["status"] == "STALE_PREVIEW"
    assert plan["allocations"] == []
    assert plan["deployableUsd"] == 0


def test_refresh_failure_does_not_return_saved_allocation():
    scope = preview_fixture()
    now = datetime.now(UTC)
    scope["_v16_load_portfolio_plan"] = lambda: {
        "status": "READY", "createdAt": (now - timedelta(minutes=2)).isoformat(),
        "allocations": [{"quoteTimestamp": now.isoformat()}], "deployableUsd": 35.93,
    }
    scope["latest_scans"] = [{"symbol": "AAPL"}]

    def unavailable(*args, **kwargs):
        raise RuntimeError("Fixture broker unavailable")

    scope["v17_live_entry_gate_pipeline"] = unavailable
    plan = scope["api_v16_portfolio_status"](None)
    assert plan["status"] == "PREVIEW_UNAVAILABLE"
    assert plan["allocations"] == []
