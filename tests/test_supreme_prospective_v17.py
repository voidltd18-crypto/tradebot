import unittest
from copy import deepcopy
from datetime import datetime,timedelta
from backend.supreme import prospective_evidence_v17 as p
from backend.supreme import robustness_v17 as r

class Contract(unittest.TestCase):
    def fixture(self):
        m=p.plan(["MSFT"],{"2027-01-04":960},"a"*64,"b"*64,"c"*64)
        t=datetime(2027,1,4,10,tzinfo=p.NY)
        f={k:dict(event_at=t.isoformat(),available_at=t.isoformat(),status="valid",value=.1,source="synthetic",source_sha256="d"*64) for k in p.REQUIRED}
        d=dict(manifest_sha256=p.digest(m),decision_at=t.isoformat(),symbol="MSFT",stream="research_only",features=f)
        def q(at):return dict(status="valid",event_at=at.isoformat(),available_at=at.isoformat(),bid="100",ask="101",bid_size="1",ask_size="1",source_sha256="e"*64)
        o=dict(decision_sha256=p.decision(m,d),symbol="MSFT",label_at=(t+timedelta(minutes=32)).isoformat(),entry_target=(t+timedelta(minutes=1)).isoformat(),exit_target=(t+timedelta(minutes=31)).isoformat(),entry=q(t+timedelta(minutes=1)),exit=q(t+timedelta(minutes=31)))
        return m,d,o
    def test_valid_label(self):
        m,d,o=self.fixture()
        self.assertAlmostEqual(p.label(m,d,o)["quote_return_pct"],100*(100/101-1))
        self.assertFalse(p.label(m,d,o)["promotion_eligible"])
    def test_holdout_calendar(self):
        with self.assertRaises(ValueError):p.plan(["MSFT"],{"2026-12-21":960},"a"*64,"b"*64,"c"*64)
        m,d,o=self.fixture()
        d["decision_at"]="2027-01-05T10:00:00-05:00"
        with self.assertRaises(ValueError):p.decision(m,d)
    def test_future_feature_rejected(self):
        m,d,o=self.fixture()
        d["features"]["relative_volume"]["available_at"]="2027-01-04T10:00:01-05:00"
        with self.assertRaises(ValueError):p.decision(m,d)
    def test_stale_quote(self):
        m,d,o=self.fixture()
        d["features"]["spread_pct"]["event_at"]="2027-01-04T09:59:54-05:00"
        with self.assertRaises(ValueError):p.decision(m,d)
    def test_missing_feature_not_zero(self):
        m,d,o=self.fixture()
        d["features"]["relative_volume"].update(status="missing",value=None)
        o["decision_sha256"]=p.decision(m,d)
        self.assertFalse(p.label(m,d,o)["feature_complete"])
    def test_missing_exit_unresolved(self):
        m,d,o=self.fixture();o["exit"]={"status":"missing"}
        self.assertIsNone(p.label(m,d,o)["quote_return_pct"])
    def test_wrong_outcome_identity_or_horizon(self):
        m,d,o=self.fixture()
        with self.assertRaises(ValueError):p.label(m,d,dict(o,decision_sha256="0"*64))
        with self.assertRaises(ValueError):p.label(m,d,dict(o,exit_target=o["entry_target"]))
        with self.assertRaises(ValueError):p.label(m,d,dict(o,label_at=o["exit_target"]))
    def test_quote_late_arrival(self):
        m,d,o=self.fixture()
        o["exit"]["available_at"]="2027-01-04T10:31:01-05:00"
        with self.assertRaises(ValueError):p.label(m,d,o)
    def test_universe_and_extra_fields(self):
        m,d,o=self.fixture()
        with self.assertRaises(ValueError):p.decision(m,dict(d,symbol="NVDA"))
        with self.assertRaises(ValueError):p.decision(m,dict(d,profit=10))
    def test_bootstrap_no_fabricated_results(self):
        self.assertIsNone(r.audit([])["break_even_residual_pct"])
        rows=[dict(intended=True,admitted=True,quote_return_pct=.1,decision_at="2026-09-01T14:00:00Z"),
              dict(intended=True,admitted=True,quote_return_pct=.1,decision_at="2026-09-08T14:00:00Z"),
              dict(intended=True,admitted=True,quote_return_pct=None,decision_at="2026-09-08T14:10:00Z")]
        result=r.audit(rows)
        self.assertAlmostEqual(result["break_even_residual_pct"],.1)
        self.assertEqual(result["missing_exit"],1)
        self.assertEqual(result["bootstrap_week"]["quote_mean_interval"],[.1,.1])
