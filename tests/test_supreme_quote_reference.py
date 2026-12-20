import unittest
from backend.supreme.quote_reference import audit

ROW=dict(symbol="MSFT",decision_at="2026-10-05T14:00:00Z",decision_id="1",rule="a",decision_price="99")
QUOTE=dict(t="2026-10-05T13:59:59.500000001Z",bp=100,ap=101,bs=10,**{"as":10})

class QuoteReferenceTests(unittest.TestCase):
    def test_latest_predecision_and_dedup(self):
        calls=[]
        def get(p):
            calls.append(p)
            return {"quotes":{"MSFT":[QUOTE]},"next_page_token":"older"}
        a=audit([ROW,ROW|{"rule":"b"}],get,lambda _:None)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0]["limit"],1)
        self.assertEqual(calls[0]["sort"],"desc")
        self.assertEqual(calls[0]["feed"],"sip")
        self.assertTrue(a["records"][0]["scanner_below_bid"])
        self.assertFalse(a["actual_scanner_quote"])

    def test_future_quote_fails(self):
        with self.assertRaises(ValueError):
            audit([ROW],lambda p:{"quotes":{"MSFT":[QUOTE|{"t":"2026-10-05T14:00:01Z"}]}},lambda _:None)

    def test_missing_and_crossed(self):
        a=audit([ROW],lambda p:{"quotes":{}},lambda _:None)
        self.assertEqual(a["records"][0]["status"],"missing_quote")
        a=audit([ROW],lambda p:{"quotes":{"MSFT":[QUOTE|{"ap":99}]}},lambda _:None)
        self.assertEqual(a["records"][0]["status"],"invalid_quote")

    def test_holdout_refused_before_network(self):
        with self.assertRaises(ValueError):
            audit([ROW|{"decision_at":"2026-11-01T00:00:00Z"}],lambda p:self.fail(),lambda _:None)
