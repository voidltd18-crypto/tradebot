import unittest
from backend.supreme.market_intelligence_v7 import context,reference_path,score_model,rank,training_ok,choose,evaluate,sample
from backend.supreme.regime_v6 import metrics

def row(i=1,at="2026-07-20T14:00:00Z",symbol="GOOG",x=(1,.1,.2,.3,.4)):
    return dict(decision_id=str(i),decision_at=at,symbol=symbol,x=x,context=dict(regime="rising",local="rising",breadth_n=5))

def quotes(i=1):
    return {f"{i}:{o}":dict(status="valid",bid="100",ask="100.01") for o in (1,5,16,31,61)}

class TestV7(unittest.TestCase):
    def test_same_time_never_used(self):
        rs=[row(i, symbol=str(i)) for i in range(1,7)]
        self.assertTrue(all(x["regime"]=="unknown" for x in context(rs).values()))
        rs.append(row(9, "2026-07-20T14:30:00Z", "X"))
        self.assertEqual(context(rs)["9"]["regime"],"rising")
    def test_local_volatility(self):
        self.assertEqual(context([row(x=(1,0,0,.9,0))])["1"]["local"],"volatile")
    def test_short_exit_unresolved(self):
        q=quotes();q["1:31"]={"status":"missing"}
        p=reference_path(row(),q,"short")
        self.assertTrue(p["admitted"]);self.assertIsNone(p["quote_return_pct"])
        self.assertEqual(p["exit_offset"],31)
    def test_delayed_price_guard(self):
        q=quotes();q["1:5"]=dict(status="valid",bid="101",ask="101.01")
        self.assertEqual(reference_path(row(),q,"delayed")["reason"],"price_ceiling")
    def test_model_abstains_without_support(self):
        m=score_model([reference_path(row(),quotes(),"fixed")])
        self.assertFalse(m["eligible"]);self.assertFalse(rank(row(),quotes(),m,"fixed")["admitted"])
    def test_unknown_always_abstains(self):
        p=reference_path(row(),quotes(),"fixed")|{"quote_return_pct":1.}
        model=score_model([p|{"decision_at":f"2026-08-{i:02d}T14:00:00Z"} for i in range(1,21)])
        self.assertTrue(model["eligible"])
        r=row()|{"context":{"regime":"unknown","local":"rising"}}
        self.assertFalse(rank(r,quotes(),model,"fixed")["admitted"])
    def test_zero_stress_return_is_not_pass(self):
        p=reference_path(row(),quotes(),"fixed")|{"quote_return_pct":.5}
        self.assertFalse(training_ok(metrics([p|{"decision_at":f"2026-08-{i:02d}T14:00:00Z"} for i in range(1,21)])))
    def test_reject_wrong_cohort(self):
        with self.assertRaises(ValueError):sample([],set())
    def test_benchmark_missing_and_volatile(self):
        from backend.supreme.benchmark_v7 import classify,summarize
        self.assertEqual(classify(None),"unknown")
        self.assertEqual(classify([["100","100","100.5","100"]]*2),"volatile")
        self.assertEqual(classify([["100","100.1","100.1","100"]]*2),"rising")
        self.assertIsNone(summarize({"SPY":[None]*15,"QQQ":[None]*15}))
    def test_benchmark_rejects_deceptive_range(self):
        from backend.supreme.benchmark_v7 import classify
        with self.assertRaises(ValueError):classify([["100","102","101","100"]]*2)
    def test_replay_rejects_unfrozen_sample(self):
        from backend.supreme.market_replay_v7 import replay
        with self.assertRaises(ValueError):replay([],set(),{})
    def test_rank_chooses_only_early_supported_policy(self):
        # Positive synthetic returns test the control flow, not performance.
        rs=[row(i, f"2026-08-{i:02d}T14:00:00Z") for i in range(1,29)]
        q={}
        for r in rs:
            i=r["decision_id"]
            q.update({f"{i}:{o}":dict(status="valid",bid="100",ask="100.01") for o in (1,5,16,31,61)})
            q[f"{i}:31"]=dict(status="valid",bid="101",ask="101.01")
            q[f"{i}:61"]=dict(status="valid",bid="101",ask="101.01")
        # 14 early samples are less than the minimum 15, so cannot qualify.
        mode,model,_=choose(rs,q)
        self.assertIsNone(mode);self.assertIsNone(model)
    def test_historical_benchmark_not_market_order(self):
        from backend.supreme.benchmark_v7 import fetch_benchmarks
        with self.assertRaises(ValueError):fetch_benchmarks({},get=lambda _:self.fail("Unexpected request"))
