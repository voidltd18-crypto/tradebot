import unittest
from datetime import date, timedelta
from backend.supreme.model_v10 import grid,sql,raw,fit,score,qualify,prepare,NAMES,FIELDS,choose
from backend.supreme.portfolio import time

class V10(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(len(set(grid())),4400)
    def test_holdout_rejected(self):
        with self.assertRaises(ValueError):sql(date(2026,10,30),date(2026,11,2))
    def test_mixed_archive_rejected(self):
        with self.assertRaises(ValueError):sql(date(2026,9,29),date(2026,10,2))
    def test_query_alignment(self):
        q=sql(date(2026,7,1),date(2026,7,8))
        self.assertIn("alpaca_bars_2026_jul_sep_v1",q)
        self.assertIn("interval '2 minutes'",q)
        self.assertIn("interval '61 minutes'",q)
        self.assertIn("LEFT JOIN LATERAL",q)
    def test_missing_grid(self):
        with self.assertRaises(ValueError):prepare([])
    def test_causal_features(self):
        r=dict(zip(FIELDS,["2026-07-01T14:05:00Z","CMG",15,15,"101","100.5","100","100","99","102","99","200","100","200000","100","101"]))
        x=raw(r);r["entry_open"]="999";r["exit_open"]=None
        self.assertEqual(raw(r),x)
        r["recent_n"]=14;self.assertIsNone(raw(r))
    def test_training_excludes_future_labels(self):
        cut=time("2026-09-01T00:00:00Z")
        rows=[dict(x=[float(i%10+j) for j in range(len(NAMES))],y=float(i%3),exit_at=(cut-timedelta(minutes=i+1)).isoformat()) for i in range(200)]
        m=fit(rows,cut)
        self.assertEqual(m,fit(rows+[dict(x=[999.]*len(NAMES),y=999.,exit_at=cut.isoformat())],cut))
    def test_fail_closed(self):
        self.assertFalse(qualify(dict(entered=0,days=0,max_share=0,missing_entry=0,unresolved=0,net={"0.5":None})))
    def test_rank_does_not_use_future_return(self):
        model=dict(mean=[0.]*len(NAMES),sd=[1.]*len(NAMES),coeff=[0.]+[1.]*len(NAMES))
        a=dict(t="2026-08-03T14:05:00Z",symbol="CMG",x=[.1]*len(NAMES),entry="100",exit="101",y=1.)
        b=dict(a,symbol="F",x=[.2]*len(NAMES))
        before=choose([a,b],model)["top1"][0]["symbol"]
        a["y"]=100.;b["y"]=-99.;b["exit"]=None
        self.assertEqual(choose([a,b],model)["top1"][0]["symbol"],before)
