import unittest
from backend.supreme.alpaca_history import export,validate,SYMBOLS

def row(t="2026-10-01T14:30:00Z"):
    return dict(t=t,o=10,h=12,l=9,c=11,v=100)

class HistoryTests(unittest.TestCase):
    def test_paginate(self):
        calls=[]
        def fetch(p):
            calls.append(p)
            if len(calls)==1:
                return {"bars":{SYMBOLS[0]:[row()]},"next_page_token":"next"}
            return {"bars":{s:[row()] for s in SYMBOLS[1:]}}
        result=export("sip",fetch,lambda _:None)
        self.assertEqual(result["rows"],10)
        self.assertEqual(calls[1]["page_token"],"next")
        self.assertEqual(calls[0]["adjustment"],"raw")
        self.assertFalse(result["independent_provider"])
    def test_bad_timestamp_and_bar(self):
        with self.assertRaises(ValueError):validate("GOOG",row("2026-11-01T00:00:00Z"))
        with self.assertRaises(ValueError):validate("GOOG",dict(row(),l=20))
    def test_incomplete(self):
        with self.assertRaises(RuntimeError):export("iex",lambda p:{"bars":{}},lambda _:None)
