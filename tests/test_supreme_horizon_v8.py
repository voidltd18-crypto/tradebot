import unittest
from backend.supreme.horizon_v8 import targets,row,paths,report,qualifies,sample
from backend.supreme.portfolio import time

def r(at="2026-10-02T14:00:00Z"):
    return dict(decision_id="1",symbol="GOOG",decision_at=at)
def evidence(r):
    return {k:("100" if t is not None else None) for k,t in targets(r).items()}
class V8(unittest.TestCase):
    def test_next_session_weekend(self):
        self.assertEqual(targets(r())["next_open"],time("2026-10-05T13:45:00Z"))
    def test_no_november(self):
        self.assertIsNone(targets(r("2026-10-30T14:00:00Z"))["next_open"])
    def test_long_horizon_not_after_close(self):
        self.assertIsNone(targets(r("2026-10-02T18:30:00Z"))["two_hour"])
    def test_missing_exit_preserved(self):
        x=r();e=evidence(x);e["next_open"]=None
        p=paths([row(x,e)],"next_open")[0]
        self.assertTrue(p["admitted"]);self.assertIsNone(p["gross_return_pct"])
        self.assertEqual(report([p])["unresolved"],1)
    def test_training_cutoff(self):
        x=r();p=paths([row(x,evidence(x))],"next_open",cutoff=time("2026-10-05T13:45:00Z"))[0]
        self.assertFalse(p["admitted"]);self.assertEqual(p["reason"],"scheduled_outside_fold")
    def test_reject_illegal_reference(self):
        x=r("2026-10-30T14:00:00Z");e=evidence(x);e["next_open"]="100"
        with self.assertRaises(ValueError):row(x,e)
    def test_abstention_not_profitable(self):
        self.assertFalse(qualifies(report([])))
    def test_reject_forged_cohort(self):
        with self.assertRaises(ValueError):sample([])
    def test_returns_use_entry_open(self):
        x=r();e=evidence(x);e["hour"]="101"
        self.assertEqual(paths([row(x,e)],"hour")[0]["gross_return_pct"],1.)
