from datetime import datetime
import unittest
from backend.supreme.session_labels import Calendar,parse

class SessionLabelsTest(unittest.TestCase):
    def setUp(self):
        days=["2026-12-18","2026-12-21","2026-12-22","2026-12-23","2026-12-24","2026-12-28"]
        self.cal=Calendar([(parse(d+"T14:30:00Z"),parse(d+("T18:00:00Z" if d.endswith("-24") else "T21:00:00Z"))) for d in days])
    def test_actual_pilot_anomaly(self):
        obs=parse("2026-12-18T21:00:01.203451Z")
        self.assertEqual(self.cal.expected(obs,1),parse("2026-12-21T15:30:00Z"))
        self.assertEqual(self.cal.check(obs,parse("2026-12-25T09:00:00Z"),1),"session_checkpoint_mismatch")
        self.assertIsNone(self.cal.check(obs,parse("2026-12-22T14:30:00Z"),24))
    def test_hour_spans_weekend(self):
        self.assertEqual(self.cal.expected(parse("2026-12-18T20:45:00Z"),1),parse("2026-12-21T15:15:00Z"))
    def test_early_close_and_coverage_fail_closed(self):
        self.assertIsNone(self.cal.expected(parse("2026-12-23T20:00:00Z"),24))
        self.assertIsNone(self.cal.expected(parse("2026-12-28T20:00:00Z"),24))
if __name__=="__main__":
    unittest.main()
