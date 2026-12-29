from datetime import datetime, timezone, timedelta
from unittest import TestCase
from backend.stock_exit_display import stock_exit_display, with_stock_exit_displays
from backend.stock_sell_preview import stock_sell_preview

class StockExitDisplayTests(TestCase):
    def setUp(self):
        self.now = datetime(2026,1,2,16,0,tzinfo=timezone.utc)
        self.position = {"symbol":"TEST","assetClass":"us_equity","entry":289.026,"qty":.2,"price":289.72}
        self.evidence = {"entry":289.026,"qty":.2,"owned":True,"bid":289.7,
                         "checkedAt":self.now.isoformat(),"quoteTimestamp":self.now.isoformat()}
        self.market={"alpacaOpen":True,"timestamp":self.now.isoformat()}
    def display(self, position=None, evidence=None, market=None, enabled=True):
        return stock_exit_display(self.position if position is None else position,
            self.evidence if evidence is None else evidence, market=self.market if market is None else market,
            execution_enabled=enabled,now=self.now)
    def test_real_target_and_cost_math(self):
        p=self.display()
        self.assertEqual(p["targetPrice"],295.68)
        self.assertAlmostEqual(p["priceRemaining"],5.96)
        self.assertAlmostEqual(p["netTargetPct"],2)
        self.assertAlmostEqual(p["estimatedCostPct"],.3)
        self.assertLess(p["estimatedNetPnl"],0) # gross positive, but below estimated costs
        self.assertGreater(p["progressPct"],10)
        self.assertLess(p["progressPct"],11)
        self.assertEqual(p["state"],"HOLD — TARGET NOT REACHED")
    def test_reached_by_bid_not_by_display_mark(self):
        above={**self.position,"price":296}
        self.assertEqual(self.display(position=above)["state"],"HOLD — TARGET NOT REACHED")
        self.assertEqual(self.display(position=above)["progressPct"],100)
        result=self.display(position=above,evidence={**self.evidence,"bid":295.68})
        self.assertEqual(result["state"],"TARGET REACHED — CHECKS REQUIRED")
        self.assertIn("still verify",result["reason"])
    def test_market_and_execution_blocks(self):
        e={**self.evidence,"bid":300}
        self.assertEqual(self.display(evidence=e,enabled=False)["state"],"AUTO SELL PAUSED")
        self.assertEqual(self.display(evidence=e,market={**self.market,"alpacaOpen":False})["state"],"MARKET CLOSED")
        self.assertEqual(self.display(evidence=e,market={"isOpen":True})["state"],"MARKET CHECK REQUIRED")
    def test_manual_or_stale_or_changed_holding(self):
        for e in ({**self.evidence,"owned":False},{**self.evidence,"qty":.1},
                  {**self.evidence,"checkedAt":(self.now-timedelta(seconds=76)).isoformat()}):
            self.assertEqual(self.display(evidence=e)["state"],"OWNERSHIP CHECK REQUIRED")
        e={**self.evidence,"quoteTimestamp":(self.now-timedelta(seconds=76)).isoformat()}
        self.assertEqual(self.display(evidence=e)["state"],"WAITING FOR BID")
        self.assertIsNone(self.display(evidence=e)["currentBid"])
    def test_missing_values_do_not_invent_zero(self):
        result=self.display(position={**self.position,"price":None})
        self.assertEqual(result["targetPrice"],295.68)
        self.assertIsNone(result["estimatedNetPnl"])
        self.assertIsNone(result["progressPct"])
        self.assertIsNone(self.display(position={**self.position,"entry":None})["targetPrice"])
    def test_snapshot_projection_preserves_balances_and_skips_crypto(self):
        snapshot={"ok":True,"account":{"cash":123},"positionDetails":[self.position,{"symbol":"BTCUSD","assetClass":"crypto"}]}
        result=with_stock_exit_displays(snapshot,{"TEST":self.evidence},market=self.market,execution_enabled=True,now=self.now)
        self.assertEqual(result["account"],snapshot["account"])
        self.assertEqual(result["positionDetails"][0]["exitDisplay"]["targetPrice"],295.68)
        self.assertNotIn("exitDisplay",snapshot["positionDetails"][0])
        self.assertNotIn("exitDisplay",result["positionDetails"][1])

    def test_enabled_health_policy_shows_explicit_pending_checks(self):
        evidence={**self.evidence,"bid":279.9,"ask":280.0}
        health={"confirmed":True,"state":"DETERIORATION CONFIRMED","reason":"Multiple signals",
                "signals":["trend","relative weakness","volume"],"barAt":self.now.isoformat(),
                "firstCheckAt":(self.now-timedelta(minutes=5)).isoformat(),"support":285,"close":280}
        result=stock_exit_display(self.position,evidence,market=self.market,execution_enabled=True,
                                  health=health,health_settings={"enabled":True,"emergencyPct":None},now=self.now)
        self.assertEqual(result["policy"],"PROFIT_OR_HEALTH_EXIT")
        self.assertEqual(result["state"],"HEALTH EXIT — CHECKS REQUIRED")
        self.assertEqual(result["health"]["state"],"DETERIORATION CONFIRMED")
        stale=stock_exit_display(self.position,evidence,market=self.market,execution_enabled=True,
            health={**health,"barAt":(self.now-timedelta(minutes=12)).isoformat()},
            health_settings={"enabled":True,"emergencyPct":None},now=self.now)
        self.assertEqual(stale["health"]["state"],"WAITING FOR HEALTH DATA")
        self.assertNotEqual(stale["state"],"HEALTH EXIT — CHECKS REQUIRED")
