import unittest
from datetime import date,datetime,timedelta,timezone
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from backend.supreme import prospective_capture_v19 as c

class ProspectiveCaptureTests(unittest.TestCase):
    def setUp(self):
        self.t=c.slots(date(2027,1,4))[0]
    def quote(self,t,late=False,stale=False):
        q={s:dict(t=c.stamp(t-timedelta(seconds=6 if stale else 2)),bp="100",ap="100.02",bs=10,**{"as":5}) for s in c.SYMBOLS}
        return c.receipt("quotes",t-timedelta(seconds=3),t+timedelta(seconds=1) if late else t-timedelta(seconds=1),dict(quotes=q))
    def bar(self,t,missing=False,future=False):
        d=t.astimezone(c.NY).replace(hour=9,minute=30);rows=[]
        while d<=t-timedelta(minutes=2):
            rows.append(dict(t=c.stamp(d),o=100,h=102,l=99,c=101,v=100));d+=timedelta(minutes=1)
        if future:rows.append(dict(t=c.stamp(t),o=100,h=102,l=99,c=101,v=100))
        b={s:list(rows) for s in c.SYMBOLS}
        if missing:b["SPY"].pop()
        return c.receipt("bars",t-timedelta(seconds=15),t-timedelta(seconds=10),dict(bars=b,next_page_token=None))
    def test_plan(self):
        self.assertEqual(len(c.MANIFEST["sessions"]),19)
        self.assertEqual(len(c.slots(date(2027,1,4))),5)
        for day in (date(2026,12,21),date(2027,1,1),date(2027,1,18),date(2027,2,1)):
            with self.assertRaises(ValueError):c.slots(day)
    def test_synthetic_decisions_and_labels(self):
        d=c.build_decisions(self.t,self.bar(self.t),self.quote(self.t))
        self.assertEqual(len(d),10)
        self.assertTrue(all(f["status"]=="valid" for x in d for f in x["record"]["features"].values()))
        a,z=self.t+timedelta(minutes=1),self.t+timedelta(minutes=31)
        y=c.build_labels(self.t,d,self.quote(a),self.quote(z),z+timedelta(seconds=1))
        self.assertEqual(len(y),10)
        self.assertLess(y[0]["verification"]["quote_return_pct"],0)
        self.assertFalse(y[0]["verification"]["promotion_eligible"])
    def test_missing_benchmark_and_quote(self):
        d=c.build_decisions(self.t,self.bar(self.t,missing=True),self.quote(self.t,stale=True))
        for x in d:
            f=x["record"]["features"]
            self.assertIsNone(f["benchmark_momentum_pct"]["value"])
            self.assertIsNone(f["spread_pct"]["value"])
    def test_late_quote(self):
        d=c.build_decisions(self.t,self.bar(self.t),self.quote(self.t,late=True))
        self.assertTrue(all(x["record"]["features"]["spread_pct"]["status"]=="missing" for x in d))
    def test_future_bar_missing(self):
        d=c.build_decisions(self.t,self.bar(self.t,future=True),self.quote(self.t))
        self.assertTrue(all(x["record"]["features"]["momentum_5m_pct"]["status"]=="missing" for x in d))
    def test_tampered_receipt(self):
        q=self.quote(self.t);q["body"]["quotes"]["MSFT"]["bp"]="10"
        with self.assertRaises(ValueError):c.build_decisions(self.t,self.bar(self.t),q)
    def test_late_exit_unresolved_and_incomplete_cohort(self):
        d=c.build_decisions(self.t,self.bar(self.t),self.quote(self.t));a,z=self.t+timedelta(minutes=1),self.t+timedelta(minutes=31)
        y=c.build_labels(self.t,d,self.quote(a),self.quote(z,late=True),z+timedelta(seconds=2))
        self.assertTrue(all(x["verification"]["quote_return_pct"] is None for x in y))
        with self.assertRaises(ValueError):c.build_labels(self.t,d[:-1],self.quote(a),self.quote(z),z+timedelta(seconds=2))
    def test_write_once(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"receipt.json";c.save_once(p,{"a":1})
            with self.assertRaises(FileExistsError):c.save_once(p,{"a":2})
    def test_no_past_or_future_requests(self):
        with patch.object(c,"now",return_value=datetime(2026,12,21,tzinfo=timezone.utc)):
            with self.assertRaises(RuntimeError):c.run_day(date(2027,1,4),"/tmp/never-created-by-test")

    def test_integrity_replay_and_explicit_absence(self):
        t=self.t;a,z=t+timedelta(minutes=1),t+timedelta(minutes=31)
        b,q,eq,xq=self.bar(t),self.quote(t),self.quote(a),self.quote(z)
        d=c.build_decisions(t,b,q);y=c.build_labels(t,d,eq,xq,z+timedelta(seconds=1))
        with TemporaryDirectory() as tmp:
            day=Path(tmp)/"2027-01-04";slot=day/"1005";slot.mkdir(parents=True)
            c.save_once(day/"plan.json",dict(manifest=c.MANIFEST,protocol=c.PROTOCOL,features=c.FEATURE_SPEC,calendar=c.CALENDAR))
            for name,body in dict(bars=b,pre_quote=q,decisions=dict(persist_started_at=c.stamp(t),decisions=d),
                    decision_commit=dict(committed_at=c.stamp(t+timedelta(seconds=1)),decisions_sha256=c.contract.digest(d)),
                    entry_quote=eq,exit_quote=xq,labels=y).items():
                c.save_once(slot/(name+".json"),body)
            m=c.audit_folder(tmp,z+timedelta(seconds=2));self.assertEqual(m["complete"],1)
            self.assertEqual(m["decisions"],10);self.assertEqual(m["resolved_quotes"],10)
            self.assertEqual(m["future"],94)
            self.assertEqual(c.audit_folder(tmp,z+timedelta(hours=2,seconds=2))["missing"],2)
            (slot/"labels.json").write_text("[]")
            with self.assertRaises(ValueError):c.audit_folder(tmp,z+timedelta(seconds=2))
