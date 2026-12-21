import unittest
from collections import Counter
from backend.supreme.broad_training import blocks,select_robust,UNIVERSE,learn_regimes
from backend.supreme.market_features import floor_at
from backend.supreme.expanded_training import END_V2

def row(i,date,symbol="QCOM",score=.6,vol=.3,outcome=1):
    return dict(decision_id=str(i),date=date,decision_at=date+"T14:00:00Z",symbol=symbol,
                score=score,x=[1,0,0,vol,0],gross_return_pct=outcome)

class Tests(unittest.TestCase):
    def test_guard(self):
        with self.assertRaises(ValueError): blocks([])
        with self.assertRaises(ValueError): floor_at(row(1,"2026-09-01"),end=END_V2)
        floor_at(row(1,"2026-09-01"),end=END_V2,universe=UNIVERSE)
        with self.assertRaises(ValueError): floor_at(row(1,"2026-11-02"),end=END_V2,universe=UNIVERSE)
    def test_causal_cap_and_missing(self):
        rows=[row(1,"2026-09-28",outcome=None),row(2,"2026-09-28"),
              row(3,"2026-09-29"),row(4,"2026-10-01"),row(5,"2026-10-01","GIS")]
        daily=set();weekly=Counter()
        a,_=select_robust(rows[:3],.5,["low"],daily=daily,weekly=weekly)
        b,rejected=select_robust(rows[3:],.5,["low"],daily=daily,weekly=weekly)
        self.assertEqual([r["decision_id"] for r in a+b],["1","3","5"])
        self.assertEqual(rejected,{"concentration_cap":1})
    def test_regime_rejections(self):
        rows=[row(1,"2026-09-01",score=.2),row(2,"2026-09-01",vol=1)]
        self.assertEqual(select_robust(rows,.5,["low"]),( [],{"score":1,"regime":1}))
    def test_no_regime_without_inner_evidence(self):
        from datetime import date,timedelta
        rows=[row(i,(date(2026,7,17)+timedelta(days=i//5)).isoformat(),outcome=-1) for i in range(100)]
        self.assertEqual(learn_regimes(rows)[1],[])
