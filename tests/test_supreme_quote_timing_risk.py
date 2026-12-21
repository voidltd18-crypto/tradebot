import unittest
from backend.supreme.quote_timing_risk import paired_risk,quote_gate
class Tests(unittest.TestCase):
    def test_missing_retained(self):
        r=[dict(decision_id="1",decision_at="2026-09-01T14:00:00Z",symbol="GOOG",quote_return_pct=None)]
        self.assertEqual(paired_risk(r,r)["unresolved"],1)
    def test_constant_paired_delta(self):
        a=[dict(decision_id="1",decision_at="2026-09-01T14:00:00Z",symbol="GOOG",quote_return_pct=1.)]
        b=[a[0]|{"quote_return_pct":.5}]
        self.assertEqual(paired_risk(a,b,repetitions=100)["interval"],[.5,.5])
    def test_no_promotion(self):
        r=dict(chosen=dict(selected=0,unresolved=0,costs={"0.2":{"mean_net_pct":None},"0.5":{"mean_net_pct":None}}),selected=[],folds=[])
        self.assertFalse(quote_gate(r)["promotion_eligible"])
        self.assertFalse(quote_gate(r)["development_gate_pass"])
