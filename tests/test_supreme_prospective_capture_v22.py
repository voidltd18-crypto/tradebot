import unittest
from datetime import date,timedelta
from unittest.mock import Mock,patch
from copy import deepcopy
from backend.supreme import prospective_capture_v22 as r
from backend.supreme import prospective_capture_v19 as c
from test_supreme_prospective_validation_v21 import fixture

class TestDurable(unittest.TestCase):
    def setUp(self):
        self.t=c.slots(date(2027,1,4))[0]
        self.raw=fixture(self.t)
    def test_schedule(self):
        t=self.t
        self.assertEqual(r.scheduled(t-timedelta(minutes=2)),(t,"entry"))
        self.assertEqual(r.scheduled(t+timedelta(minutes=29)),(t,"exit"))
        self.assertIsNone(r.scheduled(t))
        self.assertIsNone(r.scheduled(t-timedelta(days=3)))
        self.assertIsNone(r.scheduled(t+timedelta(days=14,minutes=-2)))
    def test_all_190_phases(self):
        phases=[]
        for day in r.v.DATES:
            for t in c.slots(date.fromisoformat(day)):
                phases.append(r.scheduled(t-timedelta(minutes=2)))
                phases.append(r.scheduled(t+timedelta(minutes=29)))
        self.assertEqual(len(set(phases)),190)
        self.assertNotIn(None,phases)
    def test_duplicate_entry_never_calls_provider(self):
        s=Mock();s.claim.return_value=False
        with patch.object(c,"download") as download:
            self.assertEqual(r.entry(s,self.t),"not_claimed")
            download.assert_not_called()
    def test_exit_requires_committed_entry(self):
        s=Mock();s.load.return_value={"bars":self.raw["bars"]}
        with patch.object(c,"download") as download:
            self.assertEqual(r.exit_phase(s,self.t),"missing_entry")
            s.claim.assert_not_called();download.assert_not_called()
    def test_exit_duplicate(self):
        s=Mock();s.load.return_value={k:self.raw[k] for k in r.ENTRY};s.claim.return_value=False
        with patch.object(c,"download") as download:
            self.assertEqual(r.exit_phase(s,self.t),"not_claimed");download.assert_not_called()
    def test_replay_db_times(self):
        t=self.t
        stamps=dict(bars=t-timedelta(seconds=9),pre_quote=t-timedelta(seconds=1),
                    decisions=t,decision_commit=t+timedelta(seconds=2),
                    entry_quote=t+timedelta(seconds=59),exit_quote=t+timedelta(minutes=31,seconds=-1),
                    labels=t+timedelta(minutes=31,seconds=2))
        rows,status=r.verify_db(t,self.raw,stamps,t+timedelta(minutes=34))
        self.assertEqual((len(rows),status),(10,"complete"))
        stamps["decision_commit"]=t+timedelta(seconds=58)
        with self.assertRaises(ValueError):r.verify_db(t,self.raw,stamps,t+timedelta(minutes=34))
    def test_wrong_database(self):
        conn=Mock();conn.execute.return_value.fetchone.return_value=("neondb",c.now(),True)
        with self.assertRaises(RuntimeError):r.Store(conn)
    def test_claim_only_inside_window(self):
        s=object.__new__(r.Store);s.conn=Mock()
        with patch.object(c,"now",return_value=self.t):
            self.assertFalse(s.claim(self.t,"entry"));s.conn.execute.assert_not_called()
    def test_audit_partial_even_without_events(self):
        s=Mock();s.load.return_value={};s.attempted.return_value=True
        a=r.audit(s,self.t+timedelta(minutes=34))
        self.assertEqual(a["counts"]["partial"],1)
        self.assertEqual(a["attempted_slots"],1)
        self.assertEqual(a["committed_decisions"],0)
    def test_no_network_outside_window(self):
        with patch.object(c,"now",return_value=self.t),patch("sys.argv",["x","--scheduled"]),patch.object(r,"connect") as conn:
            r.main();conn.assert_not_called()

if __name__=="__main__":unittest.main()
