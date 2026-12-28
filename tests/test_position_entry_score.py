from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
from unittest import TestCase, mock
from backend.position_entry_score import (
    init_entry_score_schema, record_entry_score, read_verified_entry_score, with_entry_scores,
)

class EntryScoreTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "test.db")
        with self.connect() as db:
            db.execute("CREATE TABLE stock_ownership_intents (symbol TEXT, client_order_id TEXT, notional TEXT, created_at TEXT)")
            init_entry_score_schema(db)
            db.execute("INSERT INTO stock_ownership_intents VALUES (?,?,?,?)",
                       ("TEST","test-1","24.10","2026-12-28T15:15:00+00:00"))
        self.receipts = '[["TEST","24.10","2026-12-28T15:15:02.100Z",0.755,0.77]]'
    def connect(self):
        return sqlite3.connect(self.db)
    def test_original_order_score_is_immutable_and_not_reused(self):
        record_entry_score(self.db,"test-1","TEST",.72,.69)
        record_entry_score(self.db,"test-1","TEST",.99,.95)
        self.assertEqual(read_verified_entry_score(self.connect,"TEST","test-1")["portfolioScore"],.72)
        self.assertIsNone(read_verified_entry_score(self.connect,"TEST","test-2"))
        self.assertIsNone(read_verified_entry_score(self.connect,"OTHER","test-1"))
    def test_recovered_log_must_match_current_verified_intent(self):
        with mock.patch.dict("os.environ", {"TRADEBOT_ENTRY_SCORE_RECOVERY_JSON":self.receipts}):
            self.assertEqual(read_verified_entry_score(self.connect,"TEST","test-1")["source"],"recovered_order_log")
            with self.connect() as db:
                db.execute("UPDATE stock_ownership_intents SET notional='25.00'")
            self.assertIsNone(read_verified_entry_score(self.connect,"TEST","test-1"))
            with self.connect() as db:
                db.execute("UPDATE stock_ownership_intents SET notional='24.10', created_at='2026-12-28T16:15:00+00:00'")
            self.assertIsNone(read_verified_entry_score(self.connect,"TEST","test-1"))
    def test_missing_or_invalid_score_never_becomes_zero(self):
        with self.assertRaises(ValueError):
            record_entry_score(self.db,"test-1","TEST",float("nan"),.7)
        self.assertIsNone(read_verified_entry_score(self.connect,"TEST","test-1"))
    def test_only_matching_fresh_positions_are_decorated(self):
        snapshot={"ok":True,"positionDetails":[{"symbol":"TEST","qty":.5,"entry":48.2,"assetClass":"us_equity"}]}
        cache={"TEST":{"qty":.5,"entry":48.2,"verifiedMonotonic":100,"score":{"portfolioScore":.755,"confidence":.77}}}
        result=with_entry_scores(snapshot,cache,101)
        self.assertEqual(result["positionDetails"][0]["entryScore"]["portfolioScore"],.755)
        self.assertNotIn("entryScore",snapshot["positionDetails"][0])
        self.assertNotIn("entryScore",with_entry_scores(snapshot,cache,500)["positionDetails"][0])
        snapshot["positionDetails"][0]["qty"]=.6
        self.assertNotIn("entryScore",with_entry_scores(snapshot,cache,101)["positionDetails"][0])
