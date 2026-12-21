import unittest
from backend.supreme.quote_timing_v4 import parse,targets,returns,choose,evaluate,OFFSETS
from backend.supreme.portfolio import time
from backend.supreme.spaced_training import digest

def row(i,dt="2026-09-01T14:00:00Z"):
    return {"decision_id":str(i),"decision_at":dt,"symbol":"GOOG"}
def quote(a="100",b="99"):
    return {"status":"valid","bid":b,"ask":a}
class Tests(unittest.TestCase):
    def test_parse(self):
        t=time("2026-09-01T14:01:00Z")
        q=dict(t="2026-09-01T14:00:59Z",bp="99",ap="100",bs=1,**{"as":1})
        self.assertEqual(parse({"quotes":{"GOOG":[q]}},"GOOG",t)["status"],"valid")
        with self.assertRaises(ValueError):parse({"quotes":{"GOOG":[q|{"t":"2026-09-01T14:00:50Z"}]}},"GOOG",t)
        self.assertEqual(parse({"quotes":{"GOOG":[q|{"bp":101}]}},"GOOG",t)["status"],"invalid")
    def test_targets(self):
        self.assertEqual(len(targets([row(1)])),5)
        with self.assertRaises(ValueError):targets([row(1,"2026-11-02T15:00:00Z")])
        with self.assertRaises(ValueError):targets([row(1),row(1)])
    def test_ask_to_bid(self):
        e={"1:1":quote(),"1:61":quote("102","101")}
        self.assertEqual(returns([row(1)],e,(1,61))[0]["quote_return_pct"],1.)
        self.assertIsNone(returns([row(1)],e,(1,31))[0]["quote_return_pct"])
    def test_train_only_minimum(self):
        rows=[row(i) for i in range(20)]
        ev={f"{i}:{o}":quote("100",str(102 if o==31 else 99)) for i in range(20) for o in OFFSETS}
        self.assertEqual(choose(rows,ev)[0],(1,31))
        self.assertEqual(choose(rows[:5],ev)[0],(1,61))
    def test_reject_bad_evidence(self):
        with self.assertRaises(ValueError):evaluate({"inner":[row(1)],"sep":[],"oct":[]},{"quotes":{},"evidence_sha256":digest({})})
