import unittest,tempfile,csv,json
from pathlib import Path
from backend.supreme.research_gate import assess
from backend.supreme.recover_spaced_cohort import reconstruct

class Tests(unittest.TestCase):
    def test_recovery_earliest_and_training_only(self):
        def row(i,t,decision="REJECTED",symbol="GOOG"):
            return ["hash","v2_setup_decisions",str(i),json.dumps([i,t,symbol,decision,"gate",10,.5,0,0,0,.1])]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"test.csv"
            with p.open("w",newline="") as f:
                csv.writer(f).writerows([row(2,"2026-07-17T14:02:00+00:00"),row(1,"2026-07-17T14:01:00.123456+00:00"),row(3,"2026-11-17T15:01:00+00:00"),row(4,"2026-07-17T15:31:00+00:00","APPROVED")])
            r=reconstruct([p])
            self.assertEqual([x["decision_id"] for x in r],["1","4"])
            self.assertEqual(r[0]["decision_at"],"2026-07-17T14:01:00.123Z")
    def test_small_concentrated_challenger_refused(self):
        r=dict(selected=[dict(symbol="MARA",decision_at="2026-08-21T14:03:25Z")]*8,
               pooled=dict(challenger=dict(selected=8,unresolved=0,costs={"0.2":dict(mean_net_pct=.05),"0.5":dict(mean_net_pct=-.25)})),
               folds=[dict(challenger=dict(selected=8))])
        a=assess(r)
        self.assertFalse(a["promotion_eligible"])
        self.assertEqual(len(a["blocks"]),5)
    def test_cannot_authorize_even_if_screen_passes(self):
        r=dict(selected=[dict(symbol=str(i%5),decision_at=f"2026-08-{i%20+1:02}T14:00:00Z") for i in range(60)],
               pooled=dict(challenger=dict(selected=60,unresolved=0,costs={"0.2":dict(mean_net_pct=.5),"0.5":dict(mean_net_pct=.2)})),
               folds=[dict(challenger=dict(selected=30))]*2)
        a=assess(r)
        self.assertTrue(a["proposed_research_screen_pass"])
        self.assertFalse(a["promotion_eligible"])
