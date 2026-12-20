import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
import test_supreme_evidence as fixture_module
from backend.supreme.extract import extract
from backend.supreme.dataset import build

class ExtractTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture_module.EvidenceTests()
        self.fixture.setUp()
        self.source=self.fixture.path
        self.destination=self.source.parent/"extract.db"
        self.clean=self.source.parent/"clean.db"
        with sqlite3.connect(self.source) as c:
            c.execute("ALTER TABLE v2_setup_decisions ADD COLUMN credential TEXT")
            c.execute("UPDATE v2_setup_decisions SET credential='synthetic-secret'")
    def tearDown(self):
        self.fixture.tearDown()
    def test_extract_is_selective_and_read_only(self):
        before=hashlib.sha256(self.source.read_bytes()).hexdigest()
        r=extract(self.source,self.destination)
        self.assertEqual(r["total_rows"],32)
        self.assertEqual(before,hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(self.destination.stat().st_mode & 0o777,0o600)
        with sqlite3.connect(self.destination) as c:
            self.assertNotIn("credential",[x[1] for x in c.execute("PRAGMA table_info(v2_setup_decisions)")])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM v2_observation_outcomes").fetchone()[0],16)
            self.assertFalse(c.execute("SELECT 1 FROM sqlite_master WHERE name='closed_trades'").fetchone())
        with self.assertRaises(ValueError): extract(self.source,self.destination)
    def test_budget_abort_leaves_no_output(self):
        with self.assertRaises(ValueError): extract(self.source,self.destination,max_rows=1)
        self.assertFalse(self.destination.exists())
        self.assertFalse(list(self.source.parent.glob(".supreme-extract-*")))
    def test_clean_partition(self):
        extract(self.source,self.destination)
        m=build(self.destination,self.clean)
        self.assertEqual(m["split"]["counts"],{"train":5,"validation":1,"test":2})
        self.assertFalse(m["promotion_eligible"])
        with sqlite3.connect(self.clean) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM targets").fetchone()[0],8)
            self.assertEqual(c.execute("SELECT count(*) FROM legacy_diagnostics").fetchone()[0],5)
            self.assertNotIn("estimated_net_return_pct",[x[1] for x in c.execute("PRAGMA table_info(features)")])
    def test_source_missing(self):
        with self.assertRaises(FileNotFoundError): extract(self.source.parent/"missing.db",self.destination)
        self.assertFalse(self.destination.exists())

if __name__=="__main__":
    unittest.main()
