import unittest
from backend.supreme.spread_gate_v5 import screen
from backend.supreme.quote_timing_v4 import targets
from backend.supreme.spaced_training import digest
class Tests(unittest.TestCase):
    def test_missing_exit_is_not_rejected(self):
        r=dict(decision_id="1",symbol="GOOG",decision_at="2026-09-01T14:00:00Z")
        g=dict(inner=[],sep=[r],oct=[])
        q={f"{i}:{o}":{"status":"missing"} for i,o in targets([r])}
        q["1:1"]=dict(status="valid",bid="100",ask="100.01",bid_size="1",ask_size="1",quote_at="2026-09-01T14:00:59Z")
        e=dict(quotes=q,evidence_sha256=digest(q))
        self.assertEqual(screen(g,e)["chosen"]["unresolved"],1)
        q["1:1"]|={"ask":"102"}
        e["evidence_sha256"]=digest(q)
        self.assertEqual(screen(g,e)["counts"]["sep"]["wide"],1)
        q["1:1"]={"status":"missing"};e["evidence_sha256"]=digest(q)
        self.assertEqual(screen(g,e)["counts"]["sep"]["unavailable_entry"],1)
