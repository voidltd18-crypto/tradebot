import unittest
from datetime import date
from backend.supreme.momentum_v9 import grid,sql,features,select,evaluate,SYMBOLS

def rows():
    out=[]
    for i,s in enumerate(sorted(SYMBOLS)):
        out.append(dict(symbol=s,recent_n=15,prior_n=15,old_close="100",
             recent_close="100.5" if i==0 else "100.1",recent_volume="2000",prior_volume="1000",
             dollar_volume="200000",entry_open="100",exit_open="101"))
    return out

class V9(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(len(list(grid())),1100)
        self.assertEqual(len(set(grid())),1100)
    def test_holdout_rejected(self):
        with self.assertRaises(ValueError):sql(date(2026,10,30),date(2026,11,2))
    def test_causal_window(self):
        query=sql(date(2026,10,1),date(2026,10,2))
        self.assertIn("interval '2 minutes'",query)
        self.assertIn("interval '61 minutes'",query)
    def test_relative_volume(self):
        rs=rows()
        self.assertEqual(select(rs,"relative_volume"),[rs[0]["symbol"]])
    def test_no_future_dependency(self):
        rs=rows(); before=select(rs,"relative_volume")
        for r in rs:r["entry_open"]=None;r["exit_open"]="999"
        self.assertEqual(select(rs,"relative_volume"),before)
    def test_no_volume_no_trade(self):
        rs=rows();rs[0]["recent_volume"]="1000"
        self.assertEqual(select(rs,"relative_volume"),[])
    def test_missing_feature(self):
        rs=rows();rs[0]["recent_n"]=14
        self.assertIsNone(features(rs[0]))
        self.assertEqual(select(rs,"relative_volume"),[])
    def test_inadequate_breadth(self):
        rs=rows()
        for r in rs[1:]:r["recent_close"]="99.9"
        self.assertEqual(select(rs,"relative_volume"),[])
    def test_incomplete_grid(self):
        with self.assertRaises(ValueError):evaluate([])
    def test_missing_exit_not_dropped(self):
        data=[]
        for t,s in grid():
            r=next(r for r in rows() if r["symbol"]==s)
            data.append(dict(r,decision_at=t.isoformat(),exit_open=None))
        result=evaluate(data)
        self.assertEqual(result["forward"]["relative_volume"]["unresolved"],80)
        self.assertFalse(result["gate"]["development_gate_pass"])
