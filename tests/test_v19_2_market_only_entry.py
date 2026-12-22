"""Offline regression: original pool ignores past trade outcomes, not live safeguards."""
import ast
import os
from pathlib import Path
from typing import Any, Dict, Tuple
from unittest.mock import Mock
import pytest

SOURCE = Path(__file__).resolve().parents[1] / "backend/legacy/monolith.py"
NAMES = {"pick_money_mode_stocks", "symbol_reputation_allows_live_buy", "memory_multiplier",
         "a_plus_gate", "calculate_confidence", "sniper_passes", "_v16_clamp", "_v16_factor_breakdown"}

def make_scope(monkeypatch):
    monkeypatch.setenv("TRADEBOT_SIMPLE_TECH_ENTRY", "false")
    fail = Mock(side_effect=AssertionError("Past trade outcomes must not be consulted"))
    scope = dict(Any=Any, Dict=Dict, Tuple=Tuple, os=os, SMART_PORTFOLIO=object(),
        can_buy_symbol=lambda s: (False, "already holding") if s == "MARA" else (True, ""),
        PDT_AWARE_MODE_ENABLED=True, today_buy_count=lambda: 0, MAX_NEW_BUYS_PER_DAY_PDT_AWARE=5,
        _symbol_reputation_active_cooldown=fail, symbol_reputation_snapshot=fail,
        v17_v2_trade_gate_with_cold_start=fail, get_memory=fail, is_temp_blacklisted=fail,
        enqueue_pool_gate_evidence=Mock(), STOCK_MEMORY_ENABLED=True,
        PREFER_SPREAD_UNDER=.005, MAX_SPREAD=.01, SNIPER_MODE_ENABLED=True,
        SNIPER_MIN_CONFIDENCE=.58, SNIPER_MIN_QUALITY=.026, SNIPER_MAX_SPREAD=.01,
        SNIPER_MIN_MOMENTUM=-.003, SNIPER_MIN_PULLBACK=.001, SNIPER_MAX_PULLBACK=.04,
        A_PLUS_GATE_ENABLED=True, A_PLUS_MIN_CONFIDENCE=.58, A_PLUS_MIN_QUALITY=.026,
        A_PLUS_MAX_SPREAD=.01, A_PLUS_REQUIRE_NON_NEGATIVE_MOMENTUM=False,
        _v16_curve_metrics=lambda s: {"return":.01,"slope":.001,"consistency":.7,
                                    "volatility":.001,"drawdown":.001,"samples":10})
    tree=ast.parse(SOURCE.read_text())
    exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in NAMES],type_ignores=[]),str(SOURCE),"exec"),scope)
    return scope, fail

def scan(symbol="AAPL", **kw):
    return dict(symbol=symbol, confidence=.85, quality_score=.08, spread=.001,
                short_momentum=.005, pullback=.02, ready_to_buy=True, **kw)

def test_historical_gate_bypassed_in_both_live_and_advisory(monkeypatch):
    scope, fail=make_scope(monkeypatch)
    for persists in (False,True):
        rows=[scan(s) for s in ("AAPL","AMD","AMZN","TSLA","SPCX")]
        audit={}
        picks=scope["pick_money_mode_stocks"](rows,persist_decisions=persists,log_rejections=False,scan_decisions=audit)
        assert len(picks)==5
        assert all(row["v2Expectancy"]["historicalGateApplied"] is False for row in picks)
        assert all(row["v2Expectancy"]["historicalApproved"] is None for row in picks)
        assert all(d["decision"]=="APPROVED" for d in audit.values())
        assert all("report-only" in d["reason"] for d in audit.values())
    fail.assert_not_called()
    assert scope["enqueue_pool_gate_evidence"].call_count==5

def test_live_signal_daily_and_ownership_blocks_unchanged(monkeypatch):
    scope, fail=make_scope(monkeypatch)
    bad_confidence=scan("META"); bad_confidence.update(quality_score=.001,spread=.009,short_momentum=-.02,pullback=.06)
    bad_trigger=scan("GOOGL"); bad_trigger["ready_to_buy"]=False
    aplus=scan("NVDA"); aplus["confidence"]=.20
    audit={}
    assert not scope["pick_money_mode_stocks"]([scan("MARA"),bad_confidence,bad_trigger,aplus],persist_decisions=False,log_rejections=False,scan_decisions=audit)
    assert {s:r["stage"] for s,r in audit.items()}=={"MARA":"account_gate","META":"sniper_gate","GOOGL":"trigger_gate","NVDA":"a_plus_gate"}
    scope["today_buy_count"]=lambda: 5
    assert not scope["pick_money_mode_stocks"]([scan()],persist_decisions=False,log_rejections=False,scan_decisions=audit)
    assert audit["AAPL"]["stage"]=="pdt_gate"
    fail.assert_not_called()

def test_no_past_trade_influence_on_confidence_or_portfolio_rank(monkeypatch):
    scope, fail=make_scope(monkeypatch)
    a=scan("AAPL",optimiserDecision={"multiplier":0})
    b=scan("AMD",optimiserDecision={"multiplier":1.25})
    assert scope["calculate_confidence"](a)==scope["calculate_confidence"](b)
    fa,fb=[scope["_v16_factor_breakdown"](s) for s in (a,b)]
    assert fa["final"]==fb["final"]
    assert fa["values"]["historicalEdge"]==.5
    assert fa["historicalEdgeApplied"] is False
    fail.assert_not_called()

def test_legacy_mode_still_checks_cooldowns(monkeypatch):
    scope, _=make_scope(monkeypatch)
    scope.update(SMART_PORTFOLIO=None,TRADEBOT_TWO_STOCK_MODE=False,SYMBOL_REPUTATION_ENABLED=True,
                 _symbol_reputation_active_cooldown=lambda s: {"expires_at":"future","score":5})
    allowed,reason,_=scope["symbol_reputation_allows_live_buy"]("AAPL")
    assert not allowed and "cooldown" in reason
