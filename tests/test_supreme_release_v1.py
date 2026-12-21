import unittest
from datetime import date,timedelta
from copy import deepcopy
from unittest.mock import Mock,patch
from backend.supreme import release_v1 as f
from backend.supreme import prospective_capture_v19 as c
from test_supreme_prospective_validation_v21 import fixture

def raw_for(t):
    return {k:v for k,v in fixture(t).items() if k in ("bars","pre_quote","decisions","decision_commit")}

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.t=c.slots(date(2027,1,19))[0]
        self.asof=self.t+timedelta(seconds=3)
        self.raw=raw_for(self.t)
        self.model=dict(manifest_sha256=f.SHA,spec_sha256=f.v.SPEC_SHA,model_sha256="a"*64,
                        prepared_at=c.stamp(f.TRAIN_END+timedelta(minutes=1)),
                        model=dict(mean=[0.]*7,scale=[1.]*7,weights=[.8]+[0.]*7))
    def test_no_model_abstains_and_keeps_all_decisions(self):
        out=f.decision_envelope(self.t,self.raw,None,self.asof)
        self.assertEqual(out["action"],"abstain")
        self.assertEqual(len(out["candidates"]),10)
        self.assertFalse(out["order_execution"])
    def test_stress_candidate_deterministic(self):
        out=f.decision_envelope(self.t,self.raw,self.model,self.asof)
        self.assertEqual(out["action"],"observe_only")
        self.assertEqual(out["stress_candidate"]["symbol"],sorted(c.UNIVERSE)[0])
        self.assertAlmostEqual(out["stress_candidate"]["forecast_net_stress_pct"],.3)
        self.assertFalse(out["promotion_eligible"])
        self.assertFalse(out["actual_fills"])
    def test_threshold_strict(self):
        self.model["model"]["weights"][0]=.5
        out=f.decision_envelope(self.t,self.raw,self.model,self.asof)
        self.assertIsNone(out["stress_candidate"])
        self.assertIsNotNone(out["top1"])
    def test_no_current_outcome_and_late_decision(self):
        with self.assertRaises(ValueError):f.decision_envelope(self.t,fixture(self.t),self.model,self.asof)
        with self.assertRaises(ValueError):f.decision_envelope(self.t,self.raw,self.model,self.t+timedelta(seconds=57))
    def test_model_after_split_refused(self):
        self.model["prepared_at"]=c.stamp(f.v.SPLIT)
        with self.assertRaises(ValueError):f.decision_envelope(self.t,self.raw,self.model,self.asof)
    def test_training_observation_only(self):
        t=c.slots(date(2027,1,4))[0]
        self.assertEqual(f.decision_envelope(t,raw_for(t),None,t+timedelta(seconds=3))["reason"],"training_observation_only")
    def test_model_insufficient_and_nontrain_refused(self):
        body=f.model_envelope([])
        self.assertIsNone(body["model"])
        with self.assertRaises(ValueError):f.model_envelope([dict(t=c.stamp(self.t))])
    def test_no_requests_outside_window(self):
        with patch.object(c,"now",return_value=self.t),patch("sys.argv",["x","--scheduled"]),patch.object(f.r,"connect") as conn:
            f.main();conn.assert_not_called()
    def test_evaluation_locked(self):
        with patch.object(c,"now",return_value=self.t),patch("sys.argv",["x","--evaluate"]),patch.object(f.r,"connect") as conn:
            with self.assertRaises(SystemExit):f.main()
            conn.assert_not_called()

if __name__=="__main__":unittest.main()
