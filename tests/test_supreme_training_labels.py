import unittest
from backend.supreme.training_labels import build,features,window,solve_ridge,evaluate
from backend.supreme.portfolio import time

def row(i=1,at="2026-08-03T13:30:49Z",symbol="GOOG",**kw):
    return dict(decision_id=str(i),decision_at=at,symbol=symbol,original_decision="APPROVED",
                confidence=.7,quality=.03,momentum=.002,pullback=.001,spread=.001)|kw

class Tests(unittest.TestCase):
    def test_strict_future_entry(self):
        e,x,v=window(time(row()["decision_at"]))
        self.assertTrue(v); self.assertGreater(e,time(row()["decision_at"]))
        self.assertEqual((x-e).total_seconds(),3600)
    def test_label_and_missing(self):
        r=build([row()],{"1":["100","101"]})[0]
        self.assertEqual(r["gross_return_pct"],1.0)
        self.assertEqual(build([row()],{})[0]["status"],"missing_entry")
        self.assertEqual(build([row()],{"1":["100",None]})[0]["status"],"missing_exit")
    def test_holdout_and_duplicate_refused(self):
        with self.assertRaises(ValueError): build([row(at="2026-10-01T13:30:00Z")],{})
        with self.assertRaises(ValueError): build([row(),row(2)],{})
        with self.assertRaises(ValueError): build([row()],{"999":[1,2]})
    def test_after_hours_rejected(self):
        r=build([row(at="2026-08-03T19:30:00Z")],{})[0]
        self.assertEqual(r["status"],"outside_session")
    def test_unknown_label_is_unresolved_in_portfolio(self):
        r=build([row(at="2026-09-01T13:30:00Z")],{})
        v=evaluate(r,[1.]+[0.]*10,"VALIDATION")["ridge_fixed"]
        self.assertEqual(v["unresolved"],1)
        self.assertIsNone(v["costs"]["0.2"]["portfolio"]["total_return_pct"])
    def test_small_sample_cannot_fit(self):
        with self.assertRaises(ValueError): solve_ridge(build([row()],{"1":[100,101]}))
    def test_fit_ignores_validation_and_handles_constant_features(self):
        x=features(row())
        train=[dict(split="TRAIN",status="matched",x=x,gross_return_pct=1.2) for _ in range(60)]
        valid=dict(split="VALIDATION",status="matched",x=x,gross_return_pct=-9999)
        a=solve_ridge(train); b=solve_ridge(train+[valid])
        self.assertEqual(a,b)
        self.assertAlmostEqual(sum(v*w for v,w in zip(x,a)),1.2,places=8)
    def test_same_utc_day_with_different_offset_rejected(self):
        with self.assertRaises(ValueError):
            build([row(),row(2,at="2026-08-03T09:31:00-04:00")],{})
    def test_split_and_feature_scaling(self):
        self.assertEqual(build([row(at="2026-09-01T13:30:00Z")],{})[0]["split"],"VALIDATION")
        self.assertEqual(len(features(row())),11)
