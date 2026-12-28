from decimal import Decimal
from types import SimpleNamespace as NS
from unittest import TestCase
from backend.smart_portfolio import PoolConfig, protected_pool_cash, read_pool_dashboard_snapshot

class Broker:
    def __init__(self):
        self.account = NS(id="test",status="ACTIVE",trading_blocked=False,account_blocked=False,
            trade_suspended_by_user=False,equity="752.80",cash="726.19",buying_power="1200",last_equity="752.85")
        self.positions=[NS(symbol="TSLA",asset_class="us_equity",qty=".25",avg_entry_price="106.44",
            current_price="106.44",market_value="26.61",unrealized_pl="0",unrealized_plpc="0")]
        self.calls=[]
    def get_account(self):
        self.calls.append("account");return self.account
    def get_all_positions(self):
        self.calls.append("positions");return self.positions
    def get(self,path,data=None):
        self.calls.append(path);return []

class DashboardSnapshotTests(TestCase):
    def snapshot(self,b):
        def details(account,rate):
            reserve=Decimal("10");buffer=Decimal("2")
            return {"reserve":reserve,"buffer":buffer,"available":protected_pool_cash(account,reserve,buffer)}
        return read_pool_dashboard_snapshot(b,PoolConfig(),1,lambda _:None,lambda:Decimal(".7824"),cash_details=details)
    def test_independent_snapshot_matches_cash_amount_after_protections(self):
        b=Broker();s=self.snapshot(b)
        self.assertTrue(s["ok"])
        self.assertEqual(s["account"]["cash"],726.19)
        self.assertEqual(s["availableUsd"],714.19)
        self.assertEqual(s["tradingCapitalUsd"],742.8)
        self.assertAlmostEqual(s["account"]["pnlDay"],-.05)
        self.assertEqual(s["openStockPositions"],1)
        self.assertEqual(s["stockLimit"],5)
        self.assertEqual(s["positionDetails"][0]["marketValue"],26.61)
        self.assertEqual(s["positionDetails"][0]["pnl"],0)
        self.assertEqual(b.calls.count("account"),1)
        self.assertEqual(b.calls.count("positions"),1)
    def test_actual_zero_cash_and_holdings(self):
        b=Broker();b.account.cash="0";b.positions=[]
        s=self.snapshot(b);self.assertTrue(s["ok"]);self.assertEqual(s["availableUsd"],0)
        self.assertEqual(s["openStockPositions"],0);self.assertEqual(s["positionDetails"],[])
    def test_missing_display_values_are_not_fabricated(self):
        b=Broker();b.positions=[NS(symbol="MP",asset_class="us_equity",qty="1")]
        d=self.snapshot(b)["positionDetails"][0];self.assertIsNone(d["price"]);self.assertIsNone(d["pnl"])
    def test_failed_broker_or_duplicate_is_not_a_zero_position_snapshot(self):
        b=Broker();b.positions*=2
        s=self.snapshot(b);self.assertFalse(s["ok"]);self.assertNotIn("positions",s)
        b=Broker();b.account.trading_blocked=True
        self.assertFalse(self.snapshot(b)["ok"])
