import unittest
from datetime import timedelta
from backend.supreme.liquidity_rank_v5 import market_vector, causal_pick, choose, fit_ridge, score, FEATURES
from backend.supreme.portfolio import time
def row(i=1, day="2026-07-20",symbol="GOOG",**kw):
    return dict(decision_id=str(i),decision_at=day+"T14:00:00Z",date=day,symbol=symbol,x=[1,.1,.2,.3,.4],score=.9,z=[.2]*len(FEATURES),gross_return_pct=.6)|kw
class Tests(unittest.TestCase):
    def test_feature_window(self):
        r=row();f=time(r["decision_at"])
        bars={(r["symbol"],f-timedelta(minutes=i)):{"c":"100","v":"100"} for i in range(16,1,-1)}
        x=market_vector(r,bars);self.assertEqual(len(x),len(FEATURES))
        bars[(r["symbol"],f)]={"c":"9999","v":"99999"}
        self.assertEqual(x,market_vector(r,bars))
        del bars[(r["symbol"],f-timedelta(minutes=2))]
        self.assertIsNone(market_vector(r,bars))
    def test_caps_and_missing(self):
        p=causal_pick([row(1,gross_return_pct=None),row(2),row(3,"2026-07-21"),row(4,"2026-07-22")],.2)
        self.assertEqual([r["decision_id"] for r in p],["1","3"])
        self.assertEqual(causal_pick([row()],None),[])
    def test_fit(self):
        m=fit_ridge([row(i) for i in range(30)])
        self.assertAlmostEqual(score(row(),m),.6)
    def test_insufficient_inner(self):
        self.assertEqual(choose([row(i) for i in range(30)]),(None,{}))
