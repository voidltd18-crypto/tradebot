import unittest
from datetime import timedelta
from backend.supreme.adaptive_exit_v12 import indexed,replay,sql,metrics
from backend.supreme.portfolio import time

R=dict(t="2026-09-01T14:05:00+00:00",symbol="PPL",entry="100",exit60="100",pre30_range=1.,fold="2026-09-01")
def path(changes=None):
    bars=[[i,"100","100","100"] for i in range(61)]
    for i,vals in (changes or {}).items():bars[i]=[i,*vals]
    return bars

class V12(unittest.TestCase):
    def test_fixed_times(self):
        d=indexed(R,path())
        for m,k in (("fixed60",60),("fixed30",30)):
            p=replay(R,d,m);self.assertEqual(time(p["exit_at"])-time(p["entry_at"]),timedelta(minutes=k))
    def test_loss_exit_delayed(self):
        d=indexed(R,path({4:["100","99","99"],6:["98","98","98"]}))
        p=replay(R,d,"adaptive")
        self.assertEqual(p["reason"],"risk_invalidation")
        self.assertEqual(p["exit"],"98")
        self.assertEqual(p["minutes"],6)
        self.assertEqual(time(p["exit_at"])-time(p["trigger_at"]),timedelta(minutes=1))
    def test_trailing(self):
        d=indexed(R,path({4:["100","101","100"],9:["101","100.5","100.5"],11:["100.4","100.4","100.4"]}))
        p=replay(R,d,"adaptive")
        self.assertEqual(p["reason"],"profit_trail")
        self.assertEqual(p["minutes"],11)
    def test_exit_bar_low_ignored(self):
        d=indexed(R,path({30:["100","90","90"]}))
        p=replay(R,d,"fixed30");self.assertEqual(p["mae"],0.)
    def test_missing_checkpoint_unresolved(self):
        d=indexed(R,[x for x in path() if x[0]!=4])
        p=replay(R,d,"adaptive");self.assertIsNone(p["y"])
        self.assertEqual(p["reason"],"missing_checkpoint")
        self.assertEqual(metrics([p])["unresolved"],1)
    def test_no_future_exit_trigger(self):
        d=indexed(R,path({4:["100","99","99"],6:["98","98","98"]}))
        a=replay(R,d,"adaptive")
        d[59]=(d[59][0],d[59][1],d[59][2]/2)
        self.assertEqual(a,replay(R,d,"adaptive"))
    def test_endpoint_disagreement(self):
        with self.assertRaises(ValueError):indexed(R,path({60:["101","101","101"]}))
    def test_holdout_refused(self):
        with self.assertRaises(ValueError):sql([dict(R,t="2026-11-02T15:05:00Z")])
    def test_missing_low_path_keeps_return(self):
        d=indexed(R,[x for x in path() if x[0]!=2])
        p=replay(R,d,"fixed60")
        self.assertEqual(p["y"],0.);self.assertIsNone(p["mae"])
