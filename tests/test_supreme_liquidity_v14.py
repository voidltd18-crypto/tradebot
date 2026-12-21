import unittest
from unittest.mock import patch
from datetime import datetime,timedelta
from backend.supreme import liquidity_v14 as v

def training():
    rows=[]
    for i in range(40):
        t=datetime(2026,7,1+i//4,10,i%4,tzinfo=v.NY)
        x=[(i%7-3)/3, .1*(i%5)]
        rows.append(dict(x=x,y=.3*x[0]-.1*x[1],decision_at=t.isoformat(),exit_at=(t+timedelta(minutes=31)).isoformat()))
    return rows

class LiquidityV14(unittest.TestCase):
    def test_feature_uses_prequote(self):
        self.assertEqual(v.features({"status":"missing"}),None)
        q=dict(status="valid",bid="99",ask="101",bid_size="30",ask_size="10")
        self.assertAlmostEqual(v.features(q)[0],.5)
    def test_prior_only(self):
        rows=training();cut=v.CUTOFFS["sep"]
        a=v.fit(rows,cut)
        future=dict(rows[0],y=999,exit_at=cut.isoformat())
        self.assertEqual(a,v.fit(rows+[future],cut))
        self.assertEqual(a["n"],40)
    def test_rank_direction(self):
        m=v.fit(training(),v.CUTOFFS["sep"])
        self.assertGreater(v.score([1,.2],m),v.score([-1,.2],m))
    def test_insufficient_training(self):
        self.assertIsNone(v.fit(training()[:10],v.CUTOFFS["sep"]))
    def test_selection_independent_of_future_label(self):
        m=v.fit(training(),v.CUTOFFS["sep"])
        r=dict(decision_id="1",symbol="MSFT",decision_at="2026-09-01T14:01:00Z",fold="sep",
               original_decision="APPROVED",x=[1,.2],entry_ok=True,y=None)
        a=v.select(r,"rank_top_quartile",m)
        b=v.select(dict(r,y=-99),"rank_top_quartile",m)
        self.assertEqual(a["admitted"],b["admitted"])
        self.assertTrue(a["admitted"])
        self.assertEqual(v.summary([a])["unresolved"],1)
    def test_missing_entry_visible(self):
        r=dict(decision_id="1",symbol="MSFT",decision_at="2026-09-01T14:01:00Z",fold="sep",
               original_decision="APPROVED",x=None,entry_ok=False,y=None)
        p=v.select(r,"all",None)
        self.assertTrue(p["intended"]);self.assertFalse(p["admitted"])
        self.assertEqual(v.summary([p])["missing_entry"],1)
        self.assertFalse(v.select(r,"stress",None)["intended"])
    def test_strict_stress_threshold(self):
        m=dict(mean=[0,0],sd=[1,1],coeff=[.5,0,0],quartile_cutoff=.5)
        r=dict(decision_id="1",symbol="MSFT",decision_at="2026-09-01T14:01:00Z",fold="sep",
               original_decision="APPROVED",x=[0,0],entry_ok=True,y=3)
        self.assertFalse(v.select(r,"stress",m)["intended"])
        self.assertTrue(v.select(r,"stress",dict(m,coeff=[.50001,0,0]))["intended"])
    def test_digest_and_timing_validation(self):
        rows=[];quotes={}
        for fold,start in [("inner",v.CUTOFFS["inner"]),("sep",v.CUTOFFS["sep"]),("oct",v.CUTOFFS["oct"])]:
            for i in range(60):
                t=start.replace(hour=10,minute=5)+timedelta(days=i//3)
                i2=str(len(rows));rows.append(dict(decision_id=i2,decision_at=t.isoformat(),symbol="S"+str(i%3),fold=fold,original_decision="REJECTED"))
                for o in (-1,1,31):
                    quotes[i2+":"+str(o)]=dict(status="valid",quote_at=(t+timedelta(minutes=o)).isoformat(),age_seconds=0.,bid="100",ask="100.1",bid_size="10",ask_size="10")
        e=dict(plan=rows,plan_sha256=v.digest(rows),quotes=quotes,evidence_sha256=v.digest(quotes),actual_fills=False,actual_costs=False,promotion_eligible=False,holdout_accessed=False)
        with patch.object(v,"PLAN_SHA",v.digest(rows)):
            v.validate(e)
            quotes["0:-1"]["quote_at"]=(v.time(quotes["0:-1"]["quote_at"])+timedelta(seconds=1)).isoformat()
            with self.assertRaises(ValueError):v.validate(e)
            e["evidence_sha256"]=v.digest(quotes)
            with self.assertRaises(ValueError):v.validate(e)
