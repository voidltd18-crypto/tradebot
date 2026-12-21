import unittest
from datetime import datetime,timedelta
from backend.supreme import expectancy_v16 as v

def row(i,day=1,symbol="MSFT",y=.8,entry=True,month=8):
    t=datetime(2026,month,day,10,tzinfo=v.NY)+timedelta(minutes=i%30)
    return dict(decision_id=str(i),symbol=symbol,decision_at=t.isoformat(),exit_at=(t+timedelta(minutes=31)).isoformat(),
        y=y,entry_ok=entry,exit_ok=y is not None,source="v14",original_decision="APPROVED",fold="inner" if month==8 else "sep")

class ExpectancyTests(unittest.TestCase):
    def test_dedup_preserves_missing_earlier(self):
        a=row(1,y=None,entry=False);b=row(2,y=5)
        self.assertEqual(v.dedup([b,a]),[a])
    def test_prior_cutoff_and_shrink(self):
        rows=[row(i,day=1+i%15,symbol="S"+str(i//15),y=.8 if i<15 else -.2) for i in range(30)]
        m=v.train(rows,v.CUTOFFS["sep"])
        self.assertEqual(m["resolved"],30)
        self.assertAlmostEqual(m["global_mean"],.3)
        self.assertAlmostEqual(m["symbols"]["S0"]["shrunk"],.6)
        future=row(123,month=9,y=100)
        self.assertEqual(v.train(rows+[future],v.CUTOFFS["sep"]),m)
        equal=dict(future,exit_at=v.CUTOFFS["sep"].isoformat())
        self.assertEqual(v.train(rows+[equal],v.CUTOFFS["sep"]),m)
    def test_small_sample_abstain(self):
        m=v.train([row(1)],v.CUTOFFS["sep"])
        self.assertFalse(v.select(row(2),"shrunk_stress",m)["intended"])
    def test_threshold_strict_and_outcome_blind(self):
        m={"symbols":{"MSFT":dict(n=6,supported=True,raw=.6,shrunk=.5)}}
        self.assertFalse(v.select(row(1),"shrunk_stress",m)["intended"])
        m["symbols"]["MSFT"]["shrunk"]=.5001
        a=v.select(row(1,y=None),"shrunk_stress",m)
        self.assertTrue(a["admitted"]);self.assertEqual(v.summary([a])["unresolved"],1)
        self.assertEqual(v.select(row(1,y=100),"shrunk_stress",m)["intended"],a["intended"])
    def test_missing_entry_visible(self):
        p=v.select(row(1,entry=False,y=None),"all",{"symbols":{}})
        self.assertEqual(v.summary([p])["missing_entry"],1)
    def test_outside_development_rejected(self):
        q=dict(status="valid",bid="100",ask="101")
        r=dict(row(1),decision_at="2026-11-02T15:00:00Z",fold="oct")
        with self.assertRaises(ValueError):v.make_row(r,q,q,"v14")
