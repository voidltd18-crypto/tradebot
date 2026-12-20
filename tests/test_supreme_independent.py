import unittest
from backend.supreme.independent import Quotes,fee_totals,promotion_blockers
from backend.supreme.portfolio import time
from decimal import Decimal

class IndependentTests(unittest.TestCase):
    def quote(self,t,bid="10",ask="10.01"):
        return dict(symbol="A",timestamp_utc=t,bid=bid,ask=ask)
    def test_excludes_same_timestamp_and_stale(self):
        q=Quotes([self.quote("2026-10-01T12:00:00Z"),self.quote("2026-10-01T12:00:30Z")])
        self.assertIsNone(q.after("A",time("2026-10-01T12:00:00Z"),20))
        self.assertEqual(q.after("A",time("2026-10-01T12:00:00Z")).ask,Decimal("10.01"))
    def test_missing_and_duplicate_quote(self):
        r=self.quote("2026-10-01T12:00:00Z")
        with self.assertRaises(ValueError): Quotes([r,r])
        self.assertIsNone(Quotes([]).after("A",time("2026-10-01T12:00:00Z")))
        with self.assertRaises(ValueError): Quotes([self.quote("2026-10-01T12:00:00Z","10","9")])
    def test_fee_missing_not_zero(self):
        r=dict(activity_id="a",order_id_sha256="a"*64,currency="USD",fee="0")
        self.assertEqual(fee_totals([r]).get(("a"*64,"USD")),0)
        self.assertIsNone(fee_totals([]).get(("a"*64,"USD")))
        with self.assertRaises(ValueError): fee_totals([r,r])
    def test_gate_defaults_fail(self):
        self.assertEqual(len(promotion_blockers()),7)
        self.assertNotIn("broker_fees",promotion_blockers(broker_fees=True))
        self.assertIn("broker_fees",promotion_blockers(broker_fees=1))
