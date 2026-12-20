import hashlib
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest

from backend.supreme.evidence import audit, chronological_split, open_snapshot, validated_outcomes


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "snapshot.db"
        c = sqlite3.connect(self.path)
        c.executescript("""
        CREATE TABLE closed_trades(qty REAL,entry_price REAL,exit_price REAL,pnl REAL,symbol TEXT,timestamp TEXT);
        CREATE TABLE v9_market_memory(observed_at TEXT,relative_volume REAL,news_score REAL);
        CREATE TABLE v2_setup_decisions(id INTEGER PRIMARY KEY,timestamp TEXT,symbol TEXT,decision TEXT,stage TEXT,price REAL,confidence REAL,quality REAL,momentum REAL,pullback REAL,spread REAL);
        CREATE TABLE v2_observation_outcomes(id INTEGER PRIMARY KEY,decision_id INTEGER,symbol TEXT,observed_at TEXT,entry_price REAL,outcome_price REAL,return_pct REAL,net_return_pct REAL,estimated_cost_pct REAL,due_at TEXT,outcome_bar_at TEXT,outcome_source TEXT,status TEXT,horizon_hours INTEGER);
        """)
        t = datetime(2026, 10, 1, 10, tzinfo=timezone.utc)
        self.base = t
        for i in range(10):
            self.insert(c,i+1,t+timedelta(days=i))
        self.insert(c,20,t+timedelta(minutes=1))  # repeated bucket
        self.insert(c,21,t+timedelta(days=1,hours=1),symbol="BTC/USD")
        self.insert(c,22,t+timedelta(days=1,hours=2),source="latest_quote")
        self.insert(c,23,t+timedelta(days=1,hours=3),net=99)
        self.insert(c,24,t+timedelta(days=1,hours=4),delay=-1)
        self.insert(c,25,t+timedelta(days=1,hours=5),status="PENDING")
        c.executemany("INSERT INTO closed_trades VALUES(?,?,?,?,?,?)",[
            (1,100,102,2,"AAA",t.isoformat()),
            (0.000001,100,102,0.000002,"AAA",t.isoformat()),
            (1,100,90,-10,"BTC/USD",t.isoformat()),
            (0,100,102,0,"AAA",t.isoformat()),
        ])
        c.executemany("INSERT INTO v9_market_memory VALUES(?,?,?)",[(t.isoformat(),1.2,None),(t.isoformat(),None,0)])
        c.commit(); c.close()

    def tearDown(self):
        self.temp.cleanup()

    def insert(self,c,i,t,symbol="AAA",source="alpaca_historical_1min_close",net=0.9,delay=0,status="COMPLETE"):
        due=t+timedelta(hours=24)
        c.execute("INSERT INTO v2_setup_decisions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (i,t.isoformat(),symbol,"REJECTED","sniper_gate",100,.7,.025,.01,.02,.001))
        c.execute("INSERT INTO v2_observation_outcomes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (i,i,symbol,t.isoformat(),100,101,1,net,.1,due.isoformat(),
                   (due+timedelta(minutes=delay)).isoformat(),source,status,24))

    def test_audit_filters_and_preserves_database(self):
        digest=lambda:hashlib.sha256(self.path.read_bytes()).hexdigest()
        before=digest()
        r=audit(self.path)
        self.assertEqual(before,digest())
        self.assertEqual(r["snapshot_sha256"],before)
        self.assertFalse(r["promotion_eligible"])
        q=r["outcomes"]
        self.assertEqual(q["accepted_rows"],10)
        self.assertEqual(q["joined_complete_rows"],15)
        self.assertEqual(q["excluded"],{"repeated_symbol_time_bucket":1,"crypto_separate_research":1,
                          "unverified_checkpoint":2,"return_or_entry_mismatch":1})
        self.assertEqual(r["trade_audit"]["quality"],{"valid":3,"sub_cent_entry_value":1,"invalid":1})
        self.assertEqual(r["rich_coverage"]["finite_values"],{"relative_volume":1,"news_score":1})
        self.assertFalse(r["rich_coverage"]["used_for_model"])
        self.assertEqual(r["split"]["counts"],{"train":5,"validation":1,"test":2})
        self.assertEqual(r["split"]["purged"],2)
        self.assertNotIn("test_performance",r["split"])

    def test_connection_cannot_write(self):
        conn=open_snapshot(self.path)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM closed_trades")
        finally:
            conn.close()

    def test_missing_schema_fails_closed(self):
        other=Path(self.temp.name)/"empty.db"
        sqlite3.connect(other).close()
        r=audit(other)
        self.assertFalse(r["split"]["ready"])
        self.assertFalse(r["promotion_eligible"])
        self.assertFalse(r["tables"]["closed_trades"]["present"])
        self.assertIn("missing_outcome_columns",r["outcomes"])

    def test_wal_sidecar_refused(self):
        Path(str(self.path)+"-wal").touch()
        with self.assertRaises(ValueError):
            audit(self.path)

    def test_invalid_settings(self):
        with self.assertRaises(ValueError):
            audit(self.path,0)
        with self.assertRaises(ValueError):
            audit(self.path,24,-1)

    def test_too_few_dates(self):
        self.assertFalse(chronological_split([])["ready"])

    def test_no_label_crosses_validation_boundary(self):
        labels=[]
        for i in range(10):
            start=self.base+timedelta(days=i)
            labels.append({"start":start,"end":start+timedelta(days=5),"decision":"REJECTED",
                           "stage":"test","net_return_pct":float(i)})
        result=chronological_split(labels)
        self.assertFalse(result["ready"])
        self.assertEqual(result["counts"]["validation"],0)
        self.assertFalse(result["test_performance_reported"])

if __name__ == "__main__":
    unittest.main()
