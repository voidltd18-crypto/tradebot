import unittest
from unittest.mock import patch
from backend.supreme import legacy_audit_v15 as v

class LegacyAudit(unittest.TestCase):
    def fixture(self):
        p=dict(decision_id="1",symbol="MSFT",decision_at="2026-09-01T14:00:00.123Z",original_decision="APPROVED",fold="sep",y=.1)
        r=dict(p,decision_at="2026-09-01T14:00:00.123999Z",**dict.fromkeys(v.FIELDS,0))
        return p,r
    def test_truncation_not_nearest(self):
        p,r=self.fixture()
        with patch.object(v,"prepare",return_value=[p]):
            self.assertEqual(v.reconcile({},[r])[0]["timestamp_delta_us"],999)
            with self.assertRaises(ValueError):v.reconcile({},[dict(r,decision_at="2026-09-01T14:00:00.124000Z")])
            with self.assertRaises(ValueError):v.reconcile({},[dict(r,symbol="NVDA")])
            with self.assertRaises(ValueError):v.reconcile({},[dict(r,original_decision="REJECTED")])
            with self.assertRaises(ValueError):v.reconcile({},[r,r])
            with self.assertRaises(ValueError):v.reconcile({},[])
    def test_rank_ties(self):
        self.assertEqual(v.ranks([10,10,5]),[1.5,1.5,0])
        self.assertAlmostEqual(v.spearman([(1,3),(2,2),(3,1)]),-1)
        self.assertIsNone(v.spearman([(1,1),(1,2),(1,3)]))
    def test_history_requires_positive_samples(self):
        p,r=self.fixture()
        with patch.object(v,"prepare",return_value=[p]):
            s=v.summarize(v.reconcile({},[r]))
        self.assertEqual(s["score_association"]["historical_expectancy_pct"]["available"],0)
        self.assertEqual(s["score_association"]["confidence"]["available"],1)
