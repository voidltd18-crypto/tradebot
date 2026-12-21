import unittest
from backend.supreme.quote_portfolio_v4 import replay
class Tests(unittest.TestCase):
    def test_missing_locks(self):
        r=dict(decision_id="1",symbol="GOOG",decision_at="2026-09-01T14:00:00Z",quote_return_pct=None)
        d=dict(folds=[dict(name="sep",rule="5_31")],selected=[r],baseline_rows=[r])
        e=replay(d,costs=("0.20",))
        self.assertEqual(e["chosen"]["0.20"]["open_unvalued"],1)
        self.assertIsNone(e["chosen"]["0.20"]["total_return_pct"])
    def test_fixed_slot(self):
        r=dict(decision_id="1",symbol="GOOG",decision_at="2026-09-01T14:00:00Z",quote_return_pct=1.)
        d=dict(folds=[dict(name="sep",rule="5_31")],selected=[r],baseline_rows=[r])
        self.assertEqual(replay(d,costs=("0.20",))["chosen"]["0.20"]["total_return_pct"],"0.160")
