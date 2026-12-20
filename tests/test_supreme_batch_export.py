import hashlib
import sqlite3
import unittest
import test_supreme_evidence as fixtures
from backend.supreme.batch_export import step
from backend.supreme.dataset import build
from backend.supreme.neon_import import verify_extract

class BatchExportTest(unittest.TestCase):
    def test_resume_and_guard(self):
        f=fixtures.EvidenceTests()
        f.setUp()
        try:
            with sqlite3.connect(f.path) as c:
                c.execute("alter table v9_market_memory add column decision_id integer")
            before=hashlib.sha256(f.path.read_bytes()).hexdigest()
            dest=f.path.parent/"batch.db"
            first=step(f.path,dest,rows_per_batch=5)
            self.assertFalse(first["complete"])
            with self.assertRaisesRegex(ValueError,"Incomplete"): build(dest,f.path.parent/"clean.db")
            for _ in range(20):
                result=step(f.path,dest,rows_per_batch=5)
                if result["complete"]: break
            self.assertTrue(result["complete"])
            self.assertEqual(hashlib.sha256(f.path.read_bytes()).hexdigest(),before)
            with sqlite3.connect(dest) as c:
                m=verify_extract(c)
                self.assertEqual(m["total_rows"],34)
                self.assertFalse(m["point_in_time_snapshot"])
            with self.assertRaisesRegex(ValueError,"reconciliation"): build(dest,f.path.parent/"clean.db")
            with self.assertRaisesRegex(ValueError,"Completed"): step(f.path,dest)
        finally: f.tearDown()
if __name__=="__main__":
    unittest.main()
