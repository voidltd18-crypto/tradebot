import unittest
from backend.supreme.regime_v6 import breadth_context,path,train_rank,metrics,ranked
from backend.supreme.regime_portfolio_v6 import portfolio
def row(i=1,dt="2026-09-01T14:00:00Z",s="GOOG"):
    return dict(decision_id=str(i),decision_at=dt,symbol=s,x=[1,.1,.3,.4,.5],context={"regime":"rising"})
def quote(a="100",b="99.99"):
    return dict(status="valid",bid=b,ask=a)
def qs():
    return {f"1:{o}":quote() for o in (1,5,16,31,61)}
class Tests(unittest.TestCase):
    def test_breadth_is_strictly_prior(self):
        r=[row(i,"2026-09-01T13:59:00Z",str(i)) for i in range(2,7)]
        r.append(row());r.append(row(9,"2026-09-01T14:00:00Z","X"))
        c=breadth_context(r)
        self.assertEqual(c["1"]["regime"],"rising")
        self.assertEqual(c["9"]["breadth_n"],5)
        self.assertEqual(c["2"]["regime"],"unknown")
    def test_dynamic_delayed_exit(self):
        q=qs();q["1:16"]=quote("101","100.9");q["1:31"]=quote("99","98.99")
        p=path(row(),q)
        self.assertEqual((p["entry_offset"],p["exit_offset"]),(5,31))
        self.assertAlmostEqual(p["quote_return_pct"],-1.01)
    def test_missing_exit_stays_unresolved(self):
        q=qs();q["1:16"]=quote("101","100.9");q["1:31"]={"status":"missing"}
        p=path(row(),q)
        self.assertTrue(p["admitted"]);self.assertIsNone(p["quote_return_pct"])
        self.assertEqual(portfolio([p])["0.2"]["open_unvalued"],1)
    def test_entry_guard(self):
        q=qs();q["1:5"]=quote("100.4","100.39")
        self.assertEqual(path(row(),q)["reason"],"price_ceiling")
        q["1:5"]={"status":"missing"}
        self.assertEqual(path(row(),q)["reason"],"missing_entry_quote")
    def test_rank_abstains_on_insufficient_data(self):
        p=path(row(),qs())
        m=train_rank([p])
        self.assertFalse(m["global_eligible"])
        self.assertFalse(ranked(row(),qs(),m)["admitted"])
    def test_rank_positive_training(self):
        p=path(row(),qs())|{"quote_return_pct":1.}
        rows=[p|{"decision_at":f"2026-08-{1+i:02d}T14:00:00Z"} for i in range(20)]
        m=train_rank(rows)
        self.assertTrue(m["regimes"]["rising"]["allow"])
        self.assertFalse(m["regimes"]["unknown"]["allow"])
    def test_portfolio_settlement_equity_and_drawdown(self):
        p=path(row(),qs())|{"quote_return_pct":-1.0}
        q=portfolio([p])["0.2"]
        from decimal import Decimal
        self.assertEqual(Decimal(q["settlement_equity"]),Decimal("997.6"))
        self.assertEqual(Decimal(q["settlement_drawdown_pct"]),Decimal(".24"))
        self.assertIsNone(q["actual_mark_to_market_drawdown"])
    def test_gate_never_promotes_empty_book(self):
        from backend.supreme.regime_portfolio_v6 import gate
        result={"pooled":{"ranked":metrics([])},"paths":{"ranked":[]},"folds":[]}
        self.assertFalse(gate(result,"ranked")["development_gate_pass"])
        self.assertFalse(gate(result,"ranked")["promotion_eligible"])
    def test_replay_rejects_wrong_cohort(self):
        from backend.supreme.regime_replay_v6 import replay
        with self.assertRaisesRegex(ValueError,"Cohort mismatch"):replay([], {})
