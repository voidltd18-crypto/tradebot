from datetime import datetime,timedelta,timezone
import unittest
from backend.supreme.spaced_training import validate_cohort,fetch_evidence,evaluate
from backend.supreme.portfolio import time

def row(i=1,at="2026-07-17T14:00:10Z",slot=0):
    return dict(decision_id=str(i),decision_at=at,symbol="GOOG",original_decision="REJECTED",slot=slot)

class Tests(unittest.TestCase):
    def test_fixed_cohort_guard(self):
        with self.assertRaises(ValueError): validate_cohort([row()])
        self.assertEqual(len(validate_cohort([row()],frozen=False)),1)

    def test_reject_bad_candidates(self):
        for rows in ([row(),row(2)], [row(at="2026-11-17T15:00:00Z")],
                     [row(at="2026-07-17T13:30:10Z")],[row(slot=1)]):
            with self.assertRaises(ValueError): validate_cohort(rows,frozen=False)

    def test_fetch_exact_points_and_missing_label(self):
        f=time("2026-07-17T14:00:00Z")
        def fetch(p):
            self.assertEqual(p["feed"],"sip")
            times=[f-timedelta(minutes=k) for k in range(2,17)]+[f+timedelta(minutes=1)]
            return {"bars":{"GOOG":[dict(t=t.isoformat(),o=10,h=11,l=9,c=10,v=1) for t in times]}}
        e=fetch_evidence([row()],fetch,sleep=lambda _:None,frozen=False)
        self.assertEqual(e["summaries"]["1"],[15,"10","10","10","11","9"])
        self.assertEqual(e["prices"]["1"],["10",None])
        self.assertEqual(e["manifest"]["matched_points"],16)

    def test_duplicate_bar_fails(self):
        b=dict(t="2026-07-17T13:58:00Z",o=10,h=11,l=9,c=10,v=1)
        with self.assertRaises(ValueError):
            fetch_evidence([row()],lambda _:{"bars":{"GOOG":[b,b]}},sleep=lambda _:None,frozen=False)

    def test_missing_id_fails(self):
        with self.assertRaises(ValueError):
            evaluate([row()],dict(summaries={},prices={}),frozen=False)

    def test_expanding_folds_and_tamper_detection(self):
        rows=[]
        day=datetime(2026,7,17,14,tzinfo=timezone.utc)
        days=[]
        while len(days)<21:
            if day.weekday()<5: days.append(day)
            day+=timedelta(days=1)
        for day in days:
            for slot in range(4):
                at=day+timedelta(minutes=slot*90)
                rows.append(row(len(rows)+1,at.isoformat(),slot))
        def fetch(p):
            a,b=time(p["start"]),time(p["end"])
            return {"bars":{"GOOG":[dict(t=(a+timedelta(minutes=k)).isoformat(),o=100,h=101,l=99,c=100,v=1)
                     for k in range(int((b-a).total_seconds()/60)+1)]}}
        e=fetch_evidence(rows,fetch,sleep=lambda _:None,frozen=False)
        result=evaluate(rows,e,frozen=False)
        self.assertEqual(result["usable"],84)
        self.assertEqual(result["folds"][0]["train_n"],36)
        self.assertEqual(result["folds"][1]["train_n"],60)
        self.assertEqual(result["pooled"]["challenger"]["selected"],0)
        e["prices"]["1"][0]="101"
        with self.assertRaises(ValueError): evaluate(rows,e,frozen=False)
