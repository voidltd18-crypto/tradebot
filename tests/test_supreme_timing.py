import unittest
from backend.supreme.timing import analyze,point,regular,START
from backend.supreme.portfolio import time

class TimingTests(unittest.TestCase):
    def row(self,**kw):
        return dict(rule="approval",decision_id="1",decision_at="2026-10-01T13:30:59Z",
                    symbol="A",status="matched",decision_price="100",
                    refetched_checkpoint_close="102",entry_open="101",exit_open="103")|kw

    def bars(self):
        return [dict(symbol="A",bar_at=point(time(self.row()["decision_at"]),o).isoformat(),open=str(100+o/100))
                for o in (1,5,15,16,31,61,20,35,65,30,45,75)]

    def test_points_are_strictly_future(self):
        at=time(self.row()["decision_at"])
        self.assertGreater(point(at,1),at)
        self.assertFalse(regular(START))

    def test_attribution_adds_and_grid_paired(self):
        v=analyze([self.row()],self.bars())["results"]["approval"]
        a=v["attribution"]
        self.assertAlmostEqual(a["entry_effect_pp"]+a["exit_effect_pp"],a["combined_effect_pp"])
        self.assertEqual(v["paired_n"],1)
        self.assertEqual(len(v["timing"]),9)
        self.assertFalse(analyze([self.row()],self.bars())["promotion_eligible"])

    def test_missing_bar_cannot_enter_common_cohort(self):
        v=analyze([self.row()],self.bars()[:-1])["results"]["approval"]
        self.assertEqual(v["paired_n"],0)
        self.assertTrue(any(x["missing_bars"]==1 for x in v["timing"]))

    def test_missing_legacy_label_still_eligible_for_intraday(self):
        v=analyze([self.row(status="missing label")],self.bars())["results"]["approval"]
        self.assertEqual(v["paired_n"],1)
        self.assertEqual(v["attribution"]["n"],0)

    def test_no_after_session_or_holdout(self):
        v=analyze([self.row(decision_at="2026-10-01T19:55:00Z")],[])["results"]["approval"]
        self.assertEqual(v["paired_n"],0)
        self.assertTrue(all(x["outside_session"]==1 for x in v["timing"]))
        with self.assertRaises(ValueError):
            analyze([self.row(decision_at="2026-11-01T00:00:00Z")],[])

    def test_prior_close_bridge_is_additive(self):
        r=self.row(decision_at="2026-10-01T13:35:59Z")
        b=[dict(symbol="A",bar_at="2026-10-01T13:34:00Z",close="100.5")]
        v=analyze([r],[],b)["results"]["approval"]["prior_close_bridge"]
        self.assertEqual(v["n"],1)
        self.assertAlmostEqual(v["decision_to_prior_effect_pp"]+v["prior_to_entry_effect_pp"],v["entry_effect_pp"])

    def test_duplicates_rejected(self):
        with self.assertRaises(ValueError): analyze([self.row(),self.row()],[])
        with self.assertRaises(ValueError): analyze([],self.bars()*2)
