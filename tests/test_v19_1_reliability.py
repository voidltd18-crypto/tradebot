"""Offline tests; no app import, broker connection, or order submission."""
import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Optional, Tuple

import pytest

from backend import stock_advisory_reads as reads
from backend.stock_broker_state import stock_account, stock_position, verify_entry_slot, open_stock_orders, BrokerStateUnverified
from backend.stock_sell_preview import stock_sell_preview


class Broker:
    def __init__(self):
        self.calls = []
        self.account = SimpleNamespace(status="ACTIVE", id="fake", trading_blocked=False,
            account_blocked=False, trade_suspended_by_user=False, equity="1000", cash="900", buying_power="900")

    def get_account(self):
        self.calls.append("account")
        return self.account

    def get_all_positions(self):
        self.calls.append("positions")
        return []

    def get(self, path, data):
        self.calls.append((path, tuple(sorted(data.items()))))
        return []


def test_advisory_scope_reuses_reads_but_execution_does_not():
    broker = Broker()
    with reads.advisory_reads():
        for symbol in ("AAPL", "AMD", "MARA"):
            cached = reads.advisory_broker(broker)
            assert stock_account(cached).cash == "900"
            assert stock_position(cached, symbol) is None
            assert verify_entry_slot(cached)
            assert not open_stock_orders(cached, symbol)
            assert not hasattr(cached, "submit_order")
        assert len(broker.calls) == 6  # account, positions, global buy check, 3 symbol checks
        with reads.execution_reads():
            assert reads.advisory_broker(broker) is broker
            stock_account(reads.advisory_broker(broker))
            assert len(broker.calls) == 7
        assert reads.advisory_active()
    assert not reads.advisory_active()
    stock_account(reads.advisory_broker(broker))
    assert len(broker.calls) == 8


def test_cache_expires_and_failures_are_not_reused(monkeypatch):
    broker = Broker()
    clock = [0]
    monkeypatch.setattr(reads, "monotonic", lambda: clock[0])
    with reads.advisory_reads():
        stock_account(reads.advisory_broker(broker))
        clock[0] = 11
        stock_account(reads.advisory_broker(broker))
        assert broker.calls == ["account", "account"]
        def fail():
            raise TimeoutError()
        with pytest.raises(TimeoutError):
            reads.advisory_cached("failure", fail)
        assert reads.advisory_cached("failure", lambda: "recovered") == "recovered"
        with pytest.raises(ValueError):
            reads.advisory_broker(broker).get("/orders", {"status": "all"})


def preview(**overrides):
    params = dict(quantity=0.673006583, entry=5.468, mark=4.7, stop=5,
                  emergency_stop=4.9, trail_active=True, trail_floor=5,
                  owned_quantity="0.673006583", execution_enabled=True, bid=4.7)
    return stock_sell_preview(**{**params, **overrides})


def test_mara_profit_floor_and_manual_protection():
    result = preview()
    assert result["profitTargetPrice"] == 5.60
    assert result["action"] == "HOLD"
    assert result["thresholdSignal"] is None
    assert preview(bid=5.59)["thresholdSignal"] is None
    assert preview(bid=5.60)["thresholdSignal"] == "AFTER-COST PROFIT FLOOR MET"
    assert preview(bid=5.60)["action"] == "HOLD"
    assert preview(bid=None)["thresholdSignal"] is None
    assert preview(bid=5.70, owned_quantity=None)["thresholdSignal"] is None
    assert preview(bid=5.70, execution_enabled=False)["thresholdSignal"] is None


def load_functions(names, scope):
    path = Path(__file__).resolve().parents[1] / "backend/legacy/monolith.py"
    tree = ast.parse(path.read_text())
    scope.update(dict(Any=Any, Dict=Dict, Optional=Optional, Tuple=Tuple,
                      datetime=datetime, timedelta=timedelta, UTC=UTC))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), scope)
    return scope


def test_advisory_reputation_rejects_weak_stock_without_starting_cooldown():
    events = []
    scope = load_functions({"symbol_reputation_allows_live_buy"}, dict(
        TRADEBOT_TWO_STOCK_MODE=False, SYMBOL_REPUTATION_ENABLED=True,
        _symbol_reputation_active_cooldown=lambda symbol: None,
        symbol_reputation_snapshot=lambda: {"AMD": {"mature": True, "score": 20, "samples": 5}},
        SYMBOL_REPUTATION_BLOCK_SCORE=40,
        _symbol_reputation_set_cooldown=lambda *args: events.append(args)))
    gate = scope["symbol_reputation_allows_live_buy"]
    with reads.advisory_reads():
        advisory = gate("AMD")
    assert not advisory[0] and events == []
    assert gate("AMD") == advisory
    assert len(events) == 1


def test_historical_evidence_labels_do_not_change_veto():
    now = datetime.now(UTC)
    data = [{"symbol": "AMD", "timestamp": (now-timedelta(days=75)).isoformat(), "pnl": -1, "pnlPct": -1}]
    scope = load_functions({"v2_symbol_expectancy"}, dict(
        closed_trades_from_db=lambda limit: data,
        _parse_trade_dt=lambda value: datetime.fromisoformat(value),
        V2_LOOKBACK_DAYS=365, V2_MIN_SYMBOL_SAMPLES=1, V2_MIN_WIN_RATE=0.5,
        V2_MIN_PROFIT_FACTOR=1.1, V2_MIN_EXPECTANCY_PCT=0.1,
        v2_forward_shadow_profile=lambda sym: {}))
    result = scope["v2_symbol_expectancy"]("AMD")
    assert not result["approved"]
    assert result["recent30dSamples"] == 0
    assert result["evidenceFreshness"] == "NO_RECENT_TRADES"
    assert result["evidenceAttribution"] == "MIXED_OR_UNVERIFIED_LEGACY_FIFO"


def test_expired_cooldown_advisory_read_does_not_write(tmp_path):
    import sqlite3
    path = tmp_path / "cooldowns.db"
    def connect():
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        return conn
    with connect() as conn:
        conn.execute("CREATE TABLE symbol_reputation_cooldowns (symbol TEXT PRIMARY KEY, expires_at TEXT, active INTEGER, updated_at TEXT)")
        conn.execute("INSERT INTO symbol_reputation_cooldowns VALUES (?, ?, 1, '')",
                     ("AMD", (datetime.now(UTC) - timedelta(days=1)).isoformat()))
    def active():
        with connect() as conn:
            return conn.execute("SELECT active FROM symbol_reputation_cooldowns").fetchone()[0]
    scope = load_functions({"_symbol_reputation_active_cooldown"}, dict(
        SQLITE_ENABLED=True, db_connect=connect, _symbol_reputation_ensure_table=lambda: None))
    cooldown = scope["_symbol_reputation_active_cooldown"]
    with reads.advisory_reads():
        assert cooldown("AMD") is None
        assert active() == 1
    assert cooldown("AMD") is None
    assert active() == 0


def test_live_pipeline_disables_advisory_cache_even_when_nested():
    observations = []
    scope = load_functions({"v17_live_entry_gate_pipeline"}, dict(
        _prioritize_first_dibs_rows=lambda scans: scans,
        pick_money_mode_stocks=lambda raw, **kw: observations.append(reads.advisory_active()) or []))
    gate = scope["v17_live_entry_gate_pipeline"]
    with reads.advisory_reads():
        gate([], persist_decisions=True, log_summary=False)
        gate([], persist_decisions=False, log_summary=False)
    assert observations == [False, True]
