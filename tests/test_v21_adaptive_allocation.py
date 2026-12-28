"""Network-free safety tests for adaptive stock sizing and planner integration."""
import tempfile
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from backend.smart_portfolio import PoolConfig, save_pool_settings, load_pool_config
from backend.stock_buy_risk import cap_stock_buy_notional
from backend.v21_adaptive_allocation import VERSION, size_order, allocation_multiplier, MAX_MULTIPLIER_UPLIFT


def scan(config, symbol="MP", score=.9, confidence=.9, volatility=.001, drawdown=.002,
         spread=.0005, count=1, samples=12):
    stamp = datetime.now(UTC).isoformat()
    return {"symbol": symbol, "quoteTimestamp": stamp, "spread": spread,
            "v16CurveMetrics": {"volatility": volatility, "drawdown": drawdown, "samples": samples},
            "adaptiveAllocationEvidence": {"version": VERSION, "symbol": symbol,
                "quoteTimestamp": stamp, "rawScore": score, "confidence": confidence,
                "qualifiedCount": count, "equityCapPct": float(config.equity_cap * 100),
                "weightPct": float(config.weight_pct), "legacyCashLimit": config.legacy_cash_limit}}


class AdaptiveAllocationTests(unittest.TestCase):
    def setUp(self):
        self.config = PoolConfig(adaptive=True, legacy_cash_limit=False, equity_cap=Decimal(".25"))

    def allocate(self, source=None, config=None, cash=750, requested=None):
        config = config or self.config
        return size_order(config=config, equity=750, protected_cash=cash,
                          scan=source or scan(config), requested=requested)["notionalUsd"]

    def test_new_curve_softens_compounded_haircuts_without_a_floor(self):
        previous = Decimal(0)
        for step in range(1001):
            base = Decimal(step) / 1000
            result = allocation_multiplier(base, legacy_cash_limit=False)
            self.assertGreaterEqual(result, previous)
            self.assertGreaterEqual(result, base)
            self.assertLessEqual(result, min(Decimal(1), base * MAX_MULTIPLIER_UPLIFT))
            self.assertEqual(allocation_multiplier(base, legacy_cash_limit=True), base)
            previous = result
        self.assertEqual(allocation_multiplier(0, legacy_cash_limit=False), 0)
        self.assertEqual(allocation_multiplier(1, legacy_cash_limit=False), 1)
        self.assertEqual(allocation_multiplier(Decimal(".0001"), legacy_cash_limit=False), Decimal(".0003"))

    def test_typical_low_multiplier_examples(self):
        # Synthetic rounded multiplier examples, not real trade/order identifiers.
        for base in (Decimal(".14"), Decimal(".15"), Decimal(".16")):
            new = allocation_multiplier(base, legacy_cash_limit=False)
            self.assertGreater(new, base * 2)
            self.assertLess(new, base * 3)
            self.assertGreater(new, Decimal(".37"))
            self.assertLess(new, Decimal(".41"))

    def test_new_curve_audit_and_zero_cash_or_strength(self):
        result = self.allocate_result()
        self.assertEqual(result["allocationCurve"], "bounded_square_root")
        self.assertGreater(result["multiplier"], result["baseMultiplier"])
        self.assertLessEqual(result["notionalUsd"] * 1.003, 187.5)
        old = PoolConfig(adaptive=True)
        old_result = self.allocate_result(config=old)
        self.assertEqual(old_result["allocationCurve"], "legacy_linear")
        self.assertEqual(old_result["baseMultiplier"], old_result["multiplier"])
        self.assertEqual(self.allocate(scan(self.config, score=0, confidence=0)), 0)
        self.assertEqual(self.allocate(cash=0), 0)

    def allocate_result(self, config=None):
        config = config or self.config
        return size_order(config=config, equity=750, protected_cash=750, scan=scan(config))

    def test_score_increases_allocation(self):
        self.assertGreater(self.allocate(scan(self.config, score=.9)), self.allocate(scan(self.config, score=.6)))

    def test_risk_can_outweigh_score(self):
        self.assertLess(self.allocate(scan(self.config, score=.95, volatility=.03, drawdown=.1)),
                        self.allocate(scan(self.config, score=.8, volatility=.0002)))

    def test_cost_adjusted_ceiling_protected_cash_and_cash_sharing(self):
        self.assertLessEqual(self.allocate() * 1.003, 187.5)
        self.assertLessEqual(self.allocate(cash=7) * 1.003, 7)
        self.assertLessEqual(self.allocate(scan(self.config, count=5), cash=750) * 1.003, 150)
        self.assertEqual(self.allocate(requested=1.23), 1.23)
        self.assertEqual(self.allocate(cash=0), 0)

    def test_old_ceiling_preserved_on_migration(self):
        old = PoolConfig(adaptive=True, weight_pct=Decimal("10.5"))
        self.assertLessEqual(self.allocate(config=old) * 1.003, 3.75)
        self.assertLessEqual(self.allocate(config=old, cash=5) * 1.003, .525)

    def test_bad_evidence_and_changed_setting_fail_closed(self):
        for kwargs in ({"volatility": float("nan")}, {"samples": 2}, {"spread": -1}, {"count": 6}, {"score": 1.1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.allocate(scan(self.config, **kwargs))
        with self.assertRaises(ValueError):
            self.allocate(scan(PoolConfig(adaptive=True)))
        stale = scan(self.config); stale["quoteTimestamp"] = "changed"
        with self.assertRaises(ValueError): self.allocate(stale)

    def test_cap_increase_requires_explicit_persistent_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            env = {"TRADEBOT_SMART_PORTFOLIO_ENABLED":"true",
                   "TRADEBOT_SMART_PORTFOLIO_SETTINGS_FILE":str(path)}
            base = load_pool_config(env)
            self.assertTrue(base.adaptive and base.legacy_cash_limit)
            self.assertEqual(base.equity_cap, Decimal(".005"))
            payload = {"weightPct": 10.5, "symbols": ["MARA", "AMZN"]}
            save_pool_settings(base, payload, path)
            self.assertEqual(load_pool_config(env).equity_cap, Decimal(".005"))
            updated = save_pool_settings(base, dict(payload, equityCapPct=25), path)
            self.assertEqual(updated.equity_cap, Decimal(".25"))
            self.assertFalse(updated.legacy_cash_limit)
            self.assertEqual(load_pool_config(env), updated)
            self.assertEqual(save_pool_settings(updated, payload, path), updated)
            for cap in (0, 100.5, "NaN", 25.1, True):
                with self.assertRaises(ValueError): save_pool_settings(updated, dict(payload, equityCapPct=cap), path)

    def test_common_cap_cannot_be_bypassed(self):
        args = dict(requested=750, equity=750, cash=750, buying_power=10000,
                    stop_distance_pct=10, minimum_order=1, max_equity_fraction=Decimal(".25"))
        with self.assertRaises(ValueError): cap_stock_buy_notional(**args)
        self.assertLessEqual(cap_stock_buy_notional(**args, configurable_equity_cap=True)*1.003, 187.5)

    def test_exact_live_order_boundary_respects_dynamic_size_and_changed_settings(self):
        from test_v20_entry_admission import FakeBroker, make_scope, freeze_row
        from unittest.mock import patch
        import os
        broker = FakeBroker()
        fixture = make_scope(broker)
        fixture.update(SMART_PORTFOLIO=self.config, adaptive_size_order=size_order)
        row = scan(self.config)
        quote = freeze_row("MP")
        row.update(quote)
        row["adaptiveAllocationEvidence"]["quoteTimestamp"] = quote["quoteTimestamp"]
        with patch.dict(os.environ, {"TRADEBOT_V20_RADAR_AUTO_ENTRY_ENABLED":"true"}):
            expected = self.allocate(row,cash=740)
            self.assertEqual(fixture["market_buy_notional"]("MP",750,scan=row), expected)
            self.assertEqual(broker.orders[0]["notional"],expected)
            fixture["SMART_PORTFOLIO"] = PoolConfig(adaptive=True)
            with self.assertRaises(ValueError):
                fixture["market_buy_notional"]("MP",750,scan=row)
            self.assertEqual(len(broker.orders),1)

    def test_actual_planner_uses_adaptive_and_only_one_order(self):
        from test_portfolio_allocation_preview import preview_fixture
        from backend.smart_portfolio import pool_target_notional
        scope = preview_fixture()
        acct = SimpleNamespace(equity=750, cash=750, buying_power=750)
        scope.update(SMART_PORTFOLIO=self.config, stock_account=lambda _: acct, trading_client=object(),
            pool_target_notional=pool_target_notional, ADAPTIVE_ALLOCATION_VERSION=VERSION,
            adaptive_size_order=size_order, smart_portfolio_available_cash=lambda _: Decimal("700"),
            ai_position_capacity_payload=lambda: {"structuralAvailableSlots": 4, "availableSlots": 4},
            AI_PORTFOLIO_MAX_ORDERS_PER_CYCLE=5,
            _v16_calibrated_score_profiles=lambda rows: [{"raw": .9, "calibrated": .9}, {"raw": .8, "calibrated": .8}],
            _first_dibs_symbol=lambda: "MARA")
        common = dict(confidence=.9, quality_score=.12, spread=.0015, short_momentum=.01,
                      pullback=.01, ready_to_buy=True, quoteTimestamp=datetime.now(UTC).isoformat(),
                      v16CurveMetrics=dict(samples=12, volatility=.001, drawdown=.002))
        plan = scope["build_v16_portfolio_plan"]([dict(common,symbol="MP"),dict(common,symbol="MARA")])
        rows = plan["internalAllocations"]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["symbol"],"MP")
        self.assertGreater(rows[0]["notionalUsd"], 3.75)
        self.assertLess(rows[0]["notionalUsd"], 187.5)
        self.assertEqual(rows[0]["adaptiveSizing"]["qualifiedBudgetCount"],2)
        self.assertEqual(self.allocate(rows[0]["scan"],cash=700,requested=rows[0]["notionalUsd"]), rows[0]["notionalUsd"])
        scope["ai_position_capacity_payload"] = lambda: {"structuralAvailableSlots":0,"availableSlots":0}
        scope["allowed_new_position_count"] = lambda: 0
        self.assertFalse(scope["build_v16_portfolio_plan"]([dict(common,symbol="MP"),dict(common,symbol="MARA")])["internalAllocations"])


if __name__ == "__main__":
    unittest.main()
