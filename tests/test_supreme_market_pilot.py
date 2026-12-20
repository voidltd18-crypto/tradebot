import unittest
from decimal import Decimal
from backend.supreme.market_pilot import PilotSeries,checkpoint_proxy
from backend.supreme.portfolio import time

def q(t,bid="100",ask="101",sym="GOOG"):
    return dict(symbol=sym,ts_recv=t,bid_px_00=bid,ask_px_00=ask,bid_sz_00="10",ask_sz_00="10")

class PilotTests(unittest.TestCase):
    def test_interval_end_not_last_trade_time(self):
        p=PilotSeries([q("2026-10-01T14:31:00Z"),q("2026-10-01T14:32:00Z","102","103")],"bbo-1m")
        self.assertEqual(p.snapshot_after("GOOG",time("2026-10-01T14:31:00Z"))[1][0],102)
        self.assertIsNone(p.snapshot_after("GOOG",time("2026-10-01T14:29:59Z")))
        out=checkpoint_proxy(p,"GOOG",time("2026-10-01T14:30:10Z"),time("2026-10-01T14:31:10Z"),0)
        self.assertAlmostEqual(float(out["estimated_net_pct"]),100*(102/101-1))
        self.assertFalse(out["actual_fill"])
    def test_conflict_and_invalid(self):
        a=q("2026-10-01T14:31:00Z")
        with self.assertRaises(ValueError):
            PilotSeries([a,dict(a,ask_px_00="102")],"bbo-1m")
        p=PilotSeries([a,a,q("2026-10-01T14:32:00Z","102","101")],"bbo-1m")
        self.assertEqual((p.duplicates,p.invalid),(1,1))
        with self.assertRaises(ValueError): PilotSeries([dict(a,symbol="AAPL")],"bbo-1m")
    def test_bar_close_not_available_early(self):
        p=PilotSeries([dict(symbol="GOOG",ts_event="2026-10-01T14:30:00Z",open="100",high="102",low="99",close="101",volume="100")],"ohlcv-1m")
        self.assertIsNone(p.close_known_by("GOOG",time("2026-10-01T14:30:59Z")))
        self.assertEqual(p.close_known_by("GOOG",time("2026-10-01T14:31:00Z"))[1],Decimal(101))
        self.assertIsNone(p.close_known_by("GOOG",time("2026-10-01T14:32:00Z")))
    def test_no_reserved_period(self):
        with self.assertRaises(ValueError):
            PilotSeries([q("2026-11-01T00:00:00Z")],"bbo-1m")
