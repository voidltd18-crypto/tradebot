import unittest
from backend.supreme.training_market import fetch_prices

C=[dict(decision_id="1",symbol="GOOG",decision_at="2026-08-03T13:30:45Z")]
def b(t,price):return dict(t=t,o=price,h=price,l=price,c=price,v=10)
class Tests(unittest.TestCase):
    def test_pages_and_exact_points(self):
        calls=[]
        def f(p):
            calls.append(p)
            if len(calls)==1:return dict(bars={"GOOG":[b("2026-08-03T13:31:00Z",100)]},next_page_token="more")
            return dict(bars={"GOOG":[b("2026-08-03T14:31:00Z",101)]})
        r=fetch_prices(C,f,lambda _:None)
        self.assertEqual(r["prices"]["1"],["100","101"])
        self.assertEqual(r["manifest"]["matched_points"],2)
        self.assertEqual(calls[0]["feed"],"sip")
        self.assertEqual(calls[1]["page_token"],"more")
    def test_missing_is_not_zero(self):
        r=fetch_prices(C,lambda p:dict(bars={}),lambda _:None)
        self.assertEqual(r["prices"]["1"],[None,None])
    def test_outside_period_rejected(self):
        with self.assertRaises(ValueError):
            fetch_prices([C[0]|{"decision_at":"2026-11-01T13:30:45Z"}],lambda _:self.fail())
    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):fetch_prices(C*2,lambda _:self.fail())
