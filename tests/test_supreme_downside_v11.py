import unittest
from datetime import date,timedelta
from backend.supreme.downside_v11 import sql,fit_risk,risk,auc,calibration,choose,prepare,FEATURES
from backend.supreme.model_v10 import NAMES
from backend.supreme.portfolio import time

class V11(unittest.TestCase):
    def test_no_holdout_sql(self):
        with self.assertRaises(ValueError):sql(date(2026,10,30),date(2026,11,2))
    def test_causal_sql(self):
        q=sql(date(2026,7,1),date(2026,7,8))
        self.assertIn("interval '31 minutes' AND g.t-interval '2 minutes'",q)
        self.assertIn("interval '1 minute' AND g.t+interval '60 minutes'",q)
        self.assertIn("alpaca_bars_2026_jul_sep_v1",q)
    def test_hash_guard(self):
        with self.assertRaises(ValueError):prepare([],[])
    def test_auc_ties(self):
        self.assertEqual(auc([dict(risk=.5,tail=0),dict(risk=.5,tail=1)]),.5)
        self.assertEqual(auc([dict(risk=.1,tail=0),dict(risk=.9,tail=1)]),1)
    def test_missing_tail(self):
        r=calibration([dict(risk=.2,tail=None),dict(risk=.2,tail=1)],.5)
        self.assertEqual(r["unknown"],1)
        self.assertEqual(r["n"],1)
    def test_training_excludes_future(self):
        cutoff=time("2026-09-01T00:00:00Z")
        rows=[dict(x_risk=[i%2]*len(FEATURES),tail=i%2,exit_at=(cutoff-timedelta(minutes=i+1)).isoformat()) for i in range(200)]
        m=fit_risk(rows,cutoff)
        self.assertEqual(m,fit_risk(rows+[dict(x_risk=[999.]*len(FEATURES),tail=1,exit_at=cutoff.isoformat())],cutoff))
        self.assertGreater(risk(rows[1],m),risk(rows[0],m))
    def test_ranking_ignores_future(self):
        ret=dict(mean=[0.]*len(NAMES),sd=[1.]*len(NAMES),coeff=[0.]+[1.]*len(NAMES))
        rm=dict(mean=[0.]*len(FEATURES),sd=[1.]*len(FEATURES),coeff=[-2.]+[.1]*len(FEATURES))
        a=dict(t="2026-08-03T14:05:00Z",symbol="CMG",x=[.1]*len(NAMES),x_risk=[.1]*len(FEATURES),tail=0,y=1.)
        b=dict(a,symbol="F",x=[.2]*len(NAMES))
        old=choose([a,b],ret,rm,False)
        a["tail"]=1;a["y"]=-10.;b["tail"]=None;b["y"]=None
        new=choose([a,b],ret,rm,False)
        for k in old:
            self.assertEqual([r["symbol"] for r in old[k]],[r["symbol"] for r in new[k]])
        self.assertEqual(new["gated"],[])
