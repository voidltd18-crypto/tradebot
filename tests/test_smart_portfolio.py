"""Smart Portfolio safety contract (synthetic broker only, no network or orders)."""
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
import json
import sqlite3

import pytest

from backend.smart_portfolio import (
    PoolConfig, load_pool_config, pool_capacity, pool_target_notional, protected_pool_cash,
    verified_vault_reserve, verify_pool_entry_asset_and_session, save_pool_settings,
)
from backend.stock_buy_risk import cap_stock_buy_notional
from backend.stock_ownership import init_stock_ownership, reserve_stock_purchase, verified_stock_quantity


def position(symbol, qty="1", kind="us_equity"):
    return SimpleNamespace(symbol=symbol, asset_class=kind, qty=qty, market_value="0.001")


class Broker:
    def __init__(self):
        self.account = SimpleNamespace(id="account", status="ACTIVE", trading_blocked=False,
            account_blocked=False, trade_suspended_by_user=False, equity="740.28", cash="700",
            buying_power="1200")
        self.positions = []
        self.open_orders = []
        self.orders = {}
        self.fills = []
        self.asset = SimpleNamespace(asset_class="us_equity", status="active", tradable=True, fractionable=True)
        self.is_open = True

    def get_account(self):
        return self.account

    def get_all_positions(self):
        return self.positions

    def get(self, path, data):
        if path == "/orders":
            return [o for o in self.open_orders if not data.get("symbols") or o["symbol"] == data["symbols"]]
        return self.fills

    def get_order_by_client_id(self, cid):
        return self.orders[cid]

    def get_asset(self, symbol):
        return self.asset

    def get_clock(self):
        return SimpleNamespace(is_open=self.is_open)

    def record_fill(self, symbol, client_id, amount):
        order = SimpleNamespace(client_order_id=client_id, id=client_id + "-broker", symbol=symbol,
            side="buy", status="filled", notional=str(amount), filled_qty="1",
            created_at=datetime.now(timezone.utc))
        self.orders[client_id] = order
        self.positions.append(position(symbol))
        self.fills.append(dict(id=order.id, activity_type="FILL", order_id=order.id,
            symbol=symbol, side="buy", qty="1", cum_qty="1",
            transaction_time=datetime.now(timezone.utc).isoformat()))


def test_pool_is_explicit_opt_in_and_bounded():
    assert load_pool_config({}) is None
    assert load_pool_config({"TRADEBOT_SMART_PORTFOLIO_ENABLED": "false"}) is None
    assert load_pool_config({"TRADEBOT_SMART_PORTFOLIO_ENABLED": "true"}).stock_limit == 5
    with pytest.raises(ValueError):
        load_pool_config({"TRADEBOT_SMART_PORTFOLIO_ENABLED": "true", "TRADEBOT_SMART_PORTFOLIO_STOCK_LIMIT": "99"})


def test_pool_cash_preserves_vault_and_prevents_margin_and_risk_override(tmp_path):
    broker = Broker()
    path = tmp_path / "vault.json"
    with pytest.raises(FileNotFoundError):
        verified_vault_reserve(path, ".80")
    path.write_text(json.dumps({"enabled": True, "bankedProfitGbp": 80}))
    reserve = verified_vault_reserve(path, ".8")
    assert reserve == Decimal(100)
    cash = protected_pool_cash(broker.account, reserve, 2)
    assert cash == Decimal(598)
    assert pool_target_notional(cash) == 11.96
    assert pool_target_notional(cash, 2) == 2
    assert pool_target_notional(cash, weight_pct=1) == 5.98
    assert pool_target_notional(cash, weight_pct=100) == 598.0
    assert pool_target_notional(cash, 15, weight_pct=100) == 15
    with pytest.raises(ValueError):
        pool_target_notional(cash, weight_pct=100.5)
    # The existing 0.5%-equity risk cap remains the final tighter order limit.
    assert cap_stock_buy_notional(requested=pool_target_notional(cash), equity=broker.account.equity,
        cash=broker.account.cash, buying_power=broker.account.buying_power, stop_distance_pct=10, minimum_order=1) == 3.69
    assert cap_stock_buy_notional(requested=pool_target_notional(cash), equity=broker.account.equity,
        cash=broker.account.cash, buying_power=broker.account.buying_power, stop_distance_pct=10,
        minimum_order=1, max_equity_fraction=Decimal(".02")) == 11.96
    path.write_text(json.dumps({"enabled": False, "bankedProfitGbp": 80}))
    with pytest.raises(ValueError):
        verified_vault_reserve(path, ".8")
    with pytest.raises(ValueError):
        protected_pool_cash(broker.account, "NaN", 2)


def test_capacity_counts_every_stock_including_mara_and_manual_dust():
    broker = Broker()
    broker.positions = [position("MARA"), position("MSFT"), position("XRPUSD", kind="crypto")]
    p = pool_capacity(broker, PoolConfig(5), 1)
    assert p["openStockPositions"] == 2 and p["openCryptoPositions"] == 1
    assert p["availableSlots"] == 3
    broker.positions += [position("META"), position("AMZN"), position("AMD")]
    assert pool_capacity(broker, PoolConfig(5), 1)["availableSlots"] == 0
    with pytest.raises(ValueError):
        PoolConfig(6)


@pytest.mark.parametrize("bad", ["pending", "duplicate", "unknown", "short", "blocked", "no_cash"])
def test_capacity_fails_closed(bad):
    broker = Broker()
    if bad == "pending":
        broker.open_orders = [{"symbol": "MARA", "id": "pending"}]
    elif bad == "duplicate":
        broker.positions = [position("AMD"), position("AMD")]
    elif bad == "unknown":
        broker.positions = [position("OTHER", kind="unknown")]
    elif bad == "short":
        broker.positions = [position("MARA", qty="-1")]
    elif bad == "blocked":
        broker.account.trading_blocked = True
    elif bad == "no_cash":
        broker.account.cash = "0"
    assert pool_capacity(broker, PoolConfig(5), 1)["availableSlots"] == 0


def test_broker_asset_and_session_must_be_verified():
    broker = Broker()
    verify_pool_entry_asset_and_session(broker, "META", PoolConfig())
    verify_pool_entry_asset_and_session(broker, "MARA", PoolConfig())
    for symbol in ("MSFT", "ORCL"):
        with pytest.raises(ValueError):
            verify_pool_entry_asset_and_session(broker, symbol, PoolConfig())
    broker.asset.fractionable = False
    with pytest.raises(ValueError):
        verify_pool_entry_asset_and_session(broker, "META", PoolConfig())
    broker.asset.fractionable = True
    broker.is_open = False
    with pytest.raises(ValueError):
        verify_pool_entry_asset_and_session(broker, "META", PoolConfig())


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "stock.db"
    def connect():
        return sqlite3.connect(path)
    with connect() as conn:
        init_stock_ownership(conn)
    return connect


def test_new_pool_stock_can_coexist_with_exact_verified_mara(ledger):
    broker = Broker()
    first = reserve_stock_purchase(ledger, broker, "MARA", 3, "account", check_capacity=lambda: True)
    broker.record_fill("MARA", first, 3)
    assert verified_stock_quantity(ledger, broker, "MARA") == 1
    # The original mode continues to deny the second purchase.
    with pytest.raises(ValueError):
        reserve_stock_purchase(ledger, broker, "META", 3, "account", check_capacity=lambda: True)
    second = reserve_stock_purchase(ledger, broker, "META", 3, "account",
        check_capacity=lambda: True, allow_verified_holdings=True)
    broker.record_fill("META", second, 3)
    assert verified_stock_quantity(ledger, broker, "MARA") == 1
    assert verified_stock_quantity(ledger, broker, "META") == 1
    # Duplicate purchase of the same held symbol always fails.
    with pytest.raises(ValueError):
        reserve_stock_purchase(ledger, broker, "META", 3, "account",
            check_capacity=lambda: True, allow_verified_holdings=True)
    # Manual unrelated holdings never acquire an ownership intent.
    broker.positions.append(position("AMZN"))
    assert verified_stock_quantity(ledger, broker, "AMZN") is None


def test_unknown_prior_intent_or_manual_change_blocks_new_buy(ledger):
    broker = Broker()
    cid = reserve_stock_purchase(ledger, broker, "MARA", 3, "account",
        check_capacity=lambda: True, allow_verified_holdings=True)
    with pytest.raises((KeyError, ValueError)):
        reserve_stock_purchase(ledger, broker, "META", 3, "account",
            check_capacity=lambda: True, allow_verified_holdings=True)
    broker.record_fill("MARA", cid, 3)
    broker.positions[0].qty = "2"
    with pytest.raises(ValueError):
        reserve_stock_purchase(ledger, broker, "META", 3, "account",
            check_capacity=lambda: True, allow_verified_holdings=True)
    assert verified_stock_quantity(ledger, broker, "MARA") is None


def test_reservation_rechecks_capacity_and_rejects_without_guard(ledger):
    broker = Broker()
    with pytest.raises(ValueError):
        reserve_stock_purchase(ledger, broker, "AMD", 3, "account", allow_verified_holdings=True)
    results = iter([True, False])
    with pytest.raises(ValueError):
        reserve_stock_purchase(ledger, broker, "AMD", 3, "account",
            check_capacity=lambda: next(results), allow_verified_holdings=True)
    with ledger() as conn:
        assert conn.execute("SELECT COUNT(*) FROM stock_ownership_intents").fetchone()[0] == 0


def test_actual_planner_limits_one_new_buy_even_with_full_buy_legacy_flags():
    from test_portfolio_allocation_preview import preview_fixture
    from datetime import UTC
    scope = preview_fixture()
    account = Broker().account
    scope.update(SMART_PORTFOLIO=PoolConfig(), stock_account=lambda broker: account, trading_client=object(),
        pool_target_notional=pool_target_notional, smart_portfolio_available_cash=lambda _: Decimal("600"),
        ai_position_capacity_payload=lambda: {"structuralAvailableSlots": 4, "availableSlots": 4},
        AI_PORTFOLIO_MAX_ORDERS_PER_CYCLE=5)
    scan = dict(confidence=.9, quality_score=.12, spread=.0015, short_momentum=.01,
        pullback=.01, ready_to_buy=True, quoteTimestamp=datetime.now(UTC).isoformat())
    scope["latest_scans"] = [dict(scan, symbol="META"), dict(scan, symbol="AMZN")]
    def plan_from_live_gates():
        decisions = {}
        eligible = scope["v17_live_entry_gate_pipeline"](
            scope["latest_scans"], persist_decisions=False, log_rejections=False, scan_decisions=decisions)
        return scope["build_v16_portfolio_plan"](eligible, manual=False, scan_decisions=list(decisions.values()))["plan"]

    plan = plan_from_live_gates()
    assert plan["status"] == "READY"
    assert plan["smartPortfolioEnabled"] is True
    assert len(plan["allocations"]) == 1
    assert plan["allocations"][0]["notionalUsd"] == 3.69
    scope["SMART_PORTFOLIO"] = PoolConfig(weight_pct=Decimal("100"))
    assert plan_from_live_gates()["allocations"][0]["notionalUsd"] == 3.69
    scope["SMART_PORTFOLIO"] = PoolConfig(equity_cap=Decimal(".02"), weight_pct=Decimal("1"))
    plan = plan_from_live_gates()
    assert plan["allocations"][0]["notionalUsd"] == 6.0
    scope["smart_portfolio_available_cash"] = lambda _: Decimal("0")
    plan = plan_from_live_gates()
    assert plan["allocations"] == []


def test_live_settings_persist_and_validate_without_changing_cap(tmp_path):
    cfg = PoolConfig(equity_cap=Decimal(".02"), adaptive=True)
    path = tmp_path / "pool.json"
    updated = save_pool_settings(cfg, {"symbols": ["META", "AMD"], "weightPct": 1.5}, path)
    assert updated.weight_pct == Decimal("1.5") and updated.symbols == {"META", "AMD"}
    assert updated.stock_limit == 5 and updated.equity_cap == Decimal(".02")
    env = {"TRADEBOT_SMART_PORTFOLIO_ENABLED": "true", "TRADEBOT_SMART_PORTFOLIO_EQUITY_CAP": ".02",
           "TRADEBOT_SMART_PORTFOLIO_SETTINGS_FILE": str(path)}
    assert load_pool_config(env) == updated
    updated = save_pool_settings(cfg, {"symbols": ["META"], "weightPct": 100}, path)
    assert updated.weight_pct == Decimal("100") and updated.equity_cap == Decimal(".02")
    assert updated.payload()["maxWeightPct"] == 100
    assert load_pool_config(env) == updated
    assert save_pool_settings(cfg, {"symbols": ["MARA"], "weightPct": 2}, tmp_path / "mara.json").symbols == {"MARA"}
    for payload in ({"symbols": ["MSFT"], "weightPct": 2}, {"symbols": ["META"], "weightPct": 100.5},
                    {"symbols": ["META"], "weightPct": 0}, {"symbols": ["META"], "weightPct": 1.1},
                    {"symbols": ["META"], "weightPct": "NaN"}):
        with pytest.raises(ValueError):
            save_pool_settings(cfg, payload, path)
    assert load_pool_config(env) == updated
    path.write_text("corrupt")
    assert load_pool_config(env).symbols == frozenset()


def test_full_and_startup_status_include_account_snapshot_time():
    import ast
    from pathlib import Path
    tree = ast.parse(Path("backend/legacy/monolith.py").read_text())
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for name in ("build_status_payload", "_quick_live_status_payload"):
        function = functions[name]
        snapshot_at = next(node for node in function.body if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "account_snapshot_at" for t in node.targets))
        account = next(node for node in function.body if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "account" for t in node.targets))
        assert snapshot_at.lineno < account.lineno
        returned = next(node.value for node in function.body if isinstance(node, ast.Return))
        fields = {k.value: v for k, v in zip(returned.keys, returned.values) if isinstance(k, ast.Constant)}
        assert isinstance(fields["accountSnapshotUpdatedAt"], ast.Name)
        assert fields["accountSnapshotUpdatedAt"].id == "account_snapshot_at"


def test_independent_pool_cash_snapshot_uses_protected_cash_and_live_holdings():
    from backend.smart_portfolio import read_pool_dashboard_snapshot
    broker = Broker()
    broker.positions = [position("MARA"), position("AMD"), position("BTCUSD", kind="crypto")]
    def snapshot(value=Decimal("597.129")):
        return read_pool_dashboard_snapshot(broker, PoolConfig(), 1, lambda account: value, lambda: Decimal(".8"))
    result = snapshot()
    assert result["ok"] and result["availableUsd"] == 597.12
    assert result["openStockPositions"] == 2 and result["availableSlots"] == 3
    assert result["positions"] == [{"symbol":"MARA","assetClass":"us_equity"},{"symbol":"AMD","assetClass":"us_equity"},{"symbol":"BTCUSD","assetClass":"crypto"}]
    assert snapshot(Decimal("0"))["availableUsd"] == 0
    assert not snapshot(Decimal("99999"))["ok"]
    broker.open_orders = [{"id":"buy","symbol":"AMD"}]
    assert snapshot()["availableSlots"] == 0
    broker.positions.append(position("AMD"))
    assert not snapshot()["ok"]
    broker.positions = []
    broker.account.trading_blocked = True
    assert not snapshot()["ok"]


def test_pool_dashboard_reads_published_plan_without_repeating_broker_gates():
    from test_portfolio_allocation_preview import preview_fixture
    from datetime import UTC, timedelta
    scope = preview_fixture()
    pool = PoolConfig()
    now = datetime.now(UTC).isoformat()
    plan = {"status": "READY", "createdAt": now, "smartPortfolioEnabled": True,
            "poolTargetWeightPct": float(pool.weight_pct), "poolSymbols": sorted(pool.symbols),
            "poolEquityCapPct": float(pool.equity_cap * 100),
            "allocations": [{"symbol": "META", "quoteTimestamp": now}], "deployableUsd": 3.69}
    scope.update(SMART_PORTFOLIO=pool, _v16_load_portfolio_plan=lambda: plan,
        _stock_scan_snapshot={"completedAt": now, "scannedCount": 10, "evaluationComplete": True},
        _dashboard_pool_cash_snapshot={"ok": True, "checkedAt": now,
            "positions": [{"symbol": "MARA", "assetClass": "us_equity"}],
            "openStockPositions": 1, "availableSlots": 4, "stockLimit": pool.stock_limit})

    def forbidden(*args, **kwargs):
        pytest.fail("Portfolio status must never perform broker or planner work")

    for name in ("v17_live_entry_gate_pipeline", "build_v16_portfolio_plan",
                 "get_all_positions", "ai_position_capacity_payload"):
        scope[name] = forbidden
    endpoint = scope["api_v16_portfolio_status"]
    cached = endpoint(None)
    assert cached["allocations"] == plan["allocations"]
    assert cached["source"] == "cache_only_live_cycle"
    assert cached["capacity"]["availableSlots"] == 4
    scope["_stock_scan_snapshot"]["evaluationComplete"] = False
    assert endpoint(None)["allocations"] == []
    scope["_stock_scan_snapshot"]["evaluationComplete"] = True
    scope["SMART_PORTFOLIO"] = PoolConfig(weight_pct=Decimal("3"))
    assert endpoint(None)["allocations"] == []
    scope["SMART_PORTFOLIO"] = pool
    stale = (datetime.now(UTC) - timedelta(seconds=301)).isoformat()
    scope["_stock_scan_snapshot"]["completedAt"] = stale
    assert endpoint(None)["allocations"] == []
    scope["_stock_scan_snapshot"]["completedAt"] = now
    scope["_dashboard_pool_cash_snapshot"]["checkedAt"] = stale
    assert endpoint(None)["capacity"]["availableSlots"] is None


def test_pool_cycle_status_queues_latest_snapshot_and_legacy_stays_synchronous():
    import ast
    import threading
    from pathlib import Path
    source = Path(__file__).resolve().parents[1] / "backend/legacy/monolith.py"
    node = next(n for n in ast.parse(source.read_text()).body
                if isinstance(n, ast.FunctionDef) and n.name == "publish_trade_cycle_status")
    updates = []
    scope = dict(SMART_PORTFOLIO=PoolConfig(), BOT_NAME="fixture",
        _pool_full_status_lock=threading.Lock(), _pool_full_status_event=threading.Event(),
        update_status=lambda name, scans: updates.append(scans))
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), scope)
    publish = scope["publish_trade_cycle_status"]
    publish([{"symbol": "META"}])
    publish([{"symbol": "AMD"}])
    assert not updates
    assert scope["_pool_full_status_event"].is_set()
    assert scope["_pool_full_status_scans"] == [{"symbol": "AMD"}]
    scope["SMART_PORTFOLIO"] = None
    publish([{"symbol": "AMZN"}])
    assert updates == [[{"symbol": "AMZN"}]]


def test_pool_gate_evidence_queue_is_nonblocking_bounded_and_snapshots_scans():
    import ast
    import copy
    import threading
    from datetime import UTC
    from pathlib import Path
    source = Path(__file__).resolve().parents[1] / "backend/legacy/monolith.py"
    node = next(n for n in ast.parse(source.read_text()).body
                if isinstance(n, ast.FunctionDef) and n.name == "enqueue_pool_gate_evidence")
    pending, inflight = {}, set()
    scope = dict(copy=copy, datetime=datetime, UTC=UTC,
        _pool_evidence_condition=threading.Condition(), _pool_evidence_pending=pending,
        _pool_evidence_inflight=inflight, _POOL_EVIDENCE_MAX_PENDING=1)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), scope)
    enqueue = scope["enqueue_pool_gate_evidence"]
    scan = {"symbol": "META", "price_curve": [{"value": 10}]}
    enqueue(scan, "REJECTED", "sniper_gate", "weak confidence")
    scan["price_curve"][0]["value"] = 20
    enqueue(scan, "REJECTED", "sniper_gate", "duplicate")
    enqueue({"symbol": "AMD"}, "REJECTED", "sniper_gate", "queue at capacity")
    key = ("META", "REJECTED", "sniper_gate")
    assert len(pending) == 1
    assert pending[key][0]["price_curve"][0]["value"] == 10
    assert pending[key][3] == "weak confidence"
    assert pending[key][5].tzinfo is UTC
    pending.clear()
    inflight.add(key)
    enqueue(scan, "REJECTED", "sniper_gate", "already processing")
    assert not pending


def test_pool_live_gate_logs_async_but_keeps_actual_rejection_and_legacy_logging():
    from test_portfolio_allocation_preview import preview_fixture
    from datetime import UTC
    scope = preview_fixture()
    enqueued, synchronously_written = [], []
    scope.update(SMART_PORTFOLIO=PoolConfig(),
                 enqueue_pool_gate_evidence=lambda *args: enqueued.append(args),
                 record_v2_setup_decision=lambda *args: synchronously_written.append(args))
    scan = dict(symbol="META", confidence=.2, quality_score=.12, spread=.0015,
                short_momentum=-.01, pullback=.01, ready_to_buy=True,
                quoteTimestamp=datetime.now(UTC).isoformat())
    gates = scope["v17_live_entry_gate_pipeline"]
    assert gates([scan], persist_decisions=True, log_rejections=False) == []
    assert len(enqueued) == 1 and enqueued[0][1:3] == ("REJECTED", "sniper_gate")
    assert not synchronously_written
    scope["SMART_PORTFOLIO"] = None
    assert gates([scan], persist_decisions=True, log_rejections=False) == []
    assert len(synchronously_written) == 1


def test_evidence_writer_collects_broker_context_before_sqlite_write_and_keeps_timestamp():
    import ast
    from pathlib import Path
    from typing import Any, Dict, Optional
    from datetime import UTC, timedelta
    source = Path(__file__).resolve().parents[1] / "backend/legacy/monolith.py"
    nodes = [n for n in ast.parse(source.read_text()).body if isinstance(n, ast.FunctionDef)
             and n.name in {"record_v2_setup_decision", "record_v4_market_dna"}]
    events = []
    captured_at = datetime.now(UTC) - timedelta(seconds=61)
    class Connection:
        def execute(self, sql, args=()):
            if "INSERT INTO v2_setup_decisions" in sql:
                events.append(("insert", args[0]))
            elif "INSERT OR REPLACE INTO v4_market_dna" in sql:
                events.append(("dna", args[-2]))
            return SimpleNamespace(lastrowid=1)
        def commit(self):
            events.append(("commit",))
        def close(self):
            pass
        def rollback(self):
            pytest.fail("Unexpected writer rollback")

    def position_count():
        assert not events, "Broker context must be collected before any write"
        events.append(("position_count",))
        return 1

    def v9(conn, decision_id, scan, decision, stage, reason, observed_at, **kwargs):
        assert observed_at == captured_at
        assert kwargs == {"pre_enriched": True, "position_count": 1}
        assert scan["poolEvidenceEnrichmentSkipped"]
        events.append(("v9",))

    def no_io(*args, **kwargs):
        pytest.fail("Evidence writer must not re-enrich a stale queued observation or call position management")

    scope = dict(globals(), Dict=Dict, Optional=Optional, Any=Any, UTC=UTC, V2_LOG_DECISIONS=True,
        TRADEBOT_V2_ENABLED=True, SQLITE_ENABLED=True, V4_MARKET_DNA_ENABLED=True, V9_ENABLED=True,
        V91_INTELLIGENCE_ENABLED=True, _v91_enrich_scan=no_io, get_all_positions=no_io,
        _v114_trace_id=lambda s: "trace", _v114_trace=lambda *a, **kw: None,
        _v2_decision_recently_logged=lambda *a: False, memory_multiplier=lambda s: 1,
        PREFER_SPREAD_UNDER=.005, MAX_SPREAD=.01, SNIPER_MIN_MOMENTUM=-.003,
        SNIPER_MIN_PULLBACK=.001, SNIPER_MAX_PULLBACK=.04, research_position_count=position_count,
        init_db=lambda: None, db_connect=Connection, V2_OUTCOME_HORIZONS_HOURS=[],
        _v179_session_due_at=lambda at, minutes: at + timedelta(minutes=minutes),
        _v4_market_regime=lambda: "UNKNOWN", _v4_session_name=lambda at: "US_MORNING",
        _v4_index_move=lambda sym: None, _v9_capture_snapshot=v9)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec"), scope)
    scope["record_v2_setup_decision"](
        {"symbol": "META", "price": 10}, "REJECTED", "sniper_gate", "weak confidence",
        captured_at=captured_at)
    assert events == [("position_count",), ("insert", captured_at.isoformat()),
                      ("dna", 1), ("v9",), ("commit",)]
