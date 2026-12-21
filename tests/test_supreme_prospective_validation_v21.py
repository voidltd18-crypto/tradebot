import json
import unittest
from copy import deepcopy
from datetime import date,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from backend.supreme import prospective_capture_v19 as c
from backend.supreme import prospective_validation_v21 as v

def fixture(t):
    start=t.replace(hour=9,minute=30);bars=[]
    while start<=t-timedelta(minutes=2):
        bars.append(dict(t=c.stamp(start),o=100,h=102,l=99,c=101,v=100))
        start+=timedelta(minutes=1)
    b=c.receipt("bars",t-timedelta(seconds=15),t-timedelta(seconds=10),
                dict(bars={s:bars for s in c.SYMBOLS},next_page_token=None))
    def quote(at):
        return c.receipt("quotes",at-timedelta(seconds=3),at-timedelta(seconds=1),
            dict(quotes={s:dict(t=c.stamp(at-timedelta(seconds=2)),bp=100,ap=100.02,bs=10,**{"as":5}) for s in c.SYMBOLS}))
    q=quote(t);ds=c.build_decisions(t,b,q)
    a,z=t+timedelta(minutes=1),t+timedelta(minutes=31)
    e,x=quote(a),quote(z)
    return dict(bars=b,pre_quote=q,decisions=dict(persist_started_at=c.stamp(t),decisions=ds),
                decision_commit=dict(committed_at=c.stamp(t+timedelta(seconds=1)),decisions_sha256=v.DIGEST(ds)),
                entry_quote=e,exit_quote=x,labels=c.build_labels(t,ds,e,x,z+timedelta(seconds=1)))

class ProspectiveValidationTests(unittest.TestCase):
    def setUp(self):
        self.t=c.slots(date(2027,1,4))[0];self.raw=fixture(self.t)
        self.asof=self.t+timedelta(minutes=34)
    def test_plan_and_cutoffs(self):
        self.assertEqual(v.MANIFEST_SHA,"9ce9f55dc03ab7f4faf43e121b192751a67abf6a5112bc6a6d4a9849711a7245")
        self.assertEqual((len(v.TRAIN_DATES),len(v.TEST_DATES)),(10,9))
        self.assertEqual(v.TEST_DATES[0],"2027-01-19")
        self.assertEqual(v.DATES[-1],"2027-01-29")
        with self.assertRaises(ValueError):v.evaluate("/nonexistent",self.asof)
    def test_replay_and_missing_outcome(self):
        rows,status=v.replay(self.t,self.raw,self.asof)
        self.assertEqual(status,"complete");self.assertEqual(len(rows),10)
        self.assertTrue(all(r["x"] is not None and r["y"]<0 for r in rows))
        partial={k:x for k,x in self.raw.items() if k not in ("exit_quote","labels")}
        rows,status=v.replay(self.t,partial,self.asof)
        self.assertEqual(status,"partial");self.assertEqual(len(rows),10)
        self.assertTrue(all(r["x"] is not None and r["y"] is None for r in rows))
    def test_tamper_and_receipt_order(self):
        raw=deepcopy(self.raw);raw["pre_quote"]["body"]["quotes"]["GOOG"]["bp"]=1
        with self.assertRaises(ValueError):v.replay(self.t,raw,self.asof)
        raw=deepcopy(self.raw);raw["decision_commit"]["committed_at"]=c.stamp(self.t+timedelta(seconds=58))
        with self.assertRaises(ValueError):v.replay(self.t,raw,self.asof)
        raw=deepcopy(self.raw);raw["labels"][0]["verification"]["quote_return_pct"]=100
        with self.assertRaises(ValueError):v.replay(self.t,raw,self.asof)
        with self.assertRaises(ValueError):v.replay(self.t,self.raw,self.t)
    def test_archive_and_guarded_export(self):
        with TemporaryDirectory() as tmp:
            day=Path(tmp)/"2027-01-04";slot=day/"1005";slot.mkdir(parents=True)
            c.save_once(day/"plan.json",v.PLAN)
            for k,x in self.raw.items():c.save_once(slot/(k+".json"),x)
            a,rows=v.snapshot(tmp,self.asof)
            self.assertEqual(a["audit"]["counts"],dict(pending=94,missing=0,partial=0,complete=1))
            self.assertEqual(len(rows),10)
            self.assertEqual(a["audit"]["planned_decisions"],950)
            sql=v.sql_export(a)
            self.assertIn("current_database() <> 'supreme_research'",sql)
            self.assertIn("immutable slot conflict",sql)
            self.assertIn("ON CONFLICT DO NOTHING",sql)
            a["evidence"][0]["raw"]["bars"]["body"]["bars"]={}
            with self.assertRaises(ValueError):v.sql_export(a)
    def rows(self):
        rows=[]
        for day in v.DATES:
            for t in c.slots(date.fromisoformat(day)):
                for i,s in enumerate(c.UNIVERSE):
                    x=[float(i)]+[0.]*6
                    rows.append(dict(t=c.stamp(t),symbol=s,decision_sha256="x",x=x,y=float(i)/10,
                                     label_at=c.stamp(t+timedelta(minutes=31,seconds=1))))
        return rows
    def test_frozen_fit_and_selection(self):
        rows=self.rows();model,info=v.fit(rows)
        self.assertEqual(info,dict(n=500,days=10));self.assertIsNotNone(model)
        picks=v.choose(rows,model);self.assertEqual(len(picks),45)
        self.assertTrue(all(r["symbol"]==c.UNIVERSE[-1] for r in picks))
        # Changing test outcomes must not change fit or pick identities.
        changed=deepcopy(rows)
        for r in changed:
            if v.local_day(r) in v.TEST_DATES:r["y"]=None
        self.assertEqual(v.fit(changed)[0],model)
        self.assertEqual([r["symbol"] for r in v.choose(changed,model)],[r["symbol"] for r in picks])
        self.assertEqual(v.metrics(v.choose(changed,model))["unresolved"],45)
        for r in rows:
            if v.local_day(r) in v.TRAIN_DATES:r["label_at"]=c.stamp(v.SPLIT)
        self.assertIsNone(v.fit(rows)[0])
    def test_empty_final_pilot_fails_closed(self):
        with TemporaryDirectory() as tmp:
            result=v.evaluate(tmp,v.CLOSE)
            self.assertIsNone(result["model"]);self.assertEqual(result["candidate_coverage"],0.)
            self.assertFalse(result["promotion_eligible"])
            self.assertIn("insufficient_resolved_dates",result["blocks"])
    def test_export_not_available_before_january(self):
        with patch.object(c,"now",return_value=v.SPLIT-timedelta(days=60)),patch("sys.argv",["x","--archive-folder","/never","--export-sql","/never.sql"]):
            with self.assertRaises(SystemExit):v.main()
