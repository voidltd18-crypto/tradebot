import unittest
from backend.supreme.expanded_training import END_V2, partition
from backend.supreme.market_features import floor_at,summarize
from backend.supreme.spaced_training import validate_cohort
from datetime import timedelta

class Tests(unittest.TestCase):
    def test_explicit_expansion_does_not_open_holdout(self):
        r=dict(decision_id="1",symbol="GOOG",decision_at="2026-10-01T14:00:00Z",original_decision="REJECTED",slot=0)
        with self.assertRaises(ValueError): floor_at(r)
        f=floor_at(r,end=END_V2)
        self.assertEqual(len(validate_cohort([r],frozen=False,end=END_V2)),1)
        self.assertEqual(summarize(r,[dict(t=(f-timedelta(minutes=2)).isoformat(),o=10,h=11,l=9,c=10,v=1)],end=END_V2)[0],1)
        with self.assertRaises(ValueError): floor_at(r|{"decision_at":"2026-11-02T15:00:00Z"},end=END_V2)
    def test_hash_guard(self):
        with self.assertRaises(ValueError): partition([])
