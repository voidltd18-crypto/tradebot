import unittest
from datetime import datetime,timedelta
from backend.supreme import calibrated_rank_v20 as c

class CalibratedRank(unittest.TestCase):
    def row(self,i=0,symbol="GOOG",y=.8,score=.6,day=None):
        t=datetime(2026,5,1,10,5,tzinfo=c.base.NY)+timedelta(days=i if day is None else day)
        return dict(t=t.isoformat(),symbol=symbol,x=[0,0,0,.2],y=y,
                    implied_gross=score,entry="100",exit="100.8",exit_at=(t+timedelta(minutes=61)).isoformat())
    def test_normalize_no_mutation(self):
        r=self.row();self.assertAlmostEqual(c.normalize(r)["y"],4)
        self.assertEqual(r["y"],.8)
        r["x"][3]=0;self.assertAlmostEqual(c.risk_units(r),.1)
    def test_prior_only(self):
        cut=datetime(2026,5,10,tzinfo=c.base.NY)
        r=[self.row(i) for i in range(20)]
        m=c.calibration(r,cut)
        self.assertEqual(m["intended"],9);self.assertFalse(m["eligible"])
        self.assertEqual(m,c.calibration(r[:9],cut))
    def test_support_and_cost_gate(self):
        syms=["A","B","C","D","E"]
        r=[self.row(i,syms[j],y=1.0) for i in range(15) for j in range(5)]
        cut=datetime(2026,6,1,tzinfo=c.base.NY)
        self.assertTrue(c.calibration(r,cut)["eligible"])
        for v in r:v["y"]=.4
        self.assertFalse(c.calibration(r,cut)["eligible"])
    def test_unknown_and_concentration(self):
        r=[self.row(i,"A",y=1.) for i in range(50)]
        r[0]["y"]=None
        m=c.calibration(r,datetime(2026,8,1,tzinfo=c.base.NY))
        self.assertIn("unresolved_prior_reference",m["reasons"])
        self.assertIn("prior_symbol_concentration",m["reasons"])
    def test_admission_causal_cap(self):
        rows=[self.row(0) for _ in range(5)]
        for i,r in enumerate(rows):
            r["t"]=(c.time(r["t"])+timedelta(hours=i)).isoformat()
        p=c.admit(rows,{"eligible":True})
        self.assertEqual(len(p["normalized_high"]),5)
        self.assertEqual(len(p["calibrated"]),2)
        p=c.admit([dict(r,y=-100,entry=None) for r in rows],{"eligible":True})
        self.assertEqual(len(p["calibrated"]),2)
        self.assertEqual(c.admit(rows,{"eligible":False})["calibrated"],[])
    def test_digest_guard(self):
        with self.assertRaises(ValueError):c.evaluate([],[])
