import unittest
from decimal import Decimal
from backend.supreme.portfolio import Candidate, simulate, time

def c(i, symbol, start, end=None, gross=None):
    return Candidate(str(i), symbol, time(start), time(end) if end else None,
                     Decimal(str(gross)) if gross is not None else None)

A = "2026-10-01T12:00:00Z"
B = "2026-10-01T13:00:00Z"
C = "2026-10-01T14:00:00Z"
END = time("2026-11-01T00:00:00Z")

class PortfolioTests(unittest.TestCase):
    def test_missing_label_locks_slot(self):
        out = simulate([c(1,"A",A),c(2,"B",B,C,10)], END, positions=1)
        self.assertEqual((out["entries"],out["skipped"],out["open_unvalued"]),(1,1,1))
        self.assertIsNone(out["total_return_pct"])

    def test_no_same_time_settlement_funding(self):
        out = simulate([c(1,"A",A,B,5),c(2,"B",B,C,10)], END,positions=1)
        self.assertEqual(out["entries"],1)
        self.assertEqual(Decimal(out["realized_pnl"]),Decimal("48.00"))

    def test_costs_and_duplicate_symbol(self):
        out = simulate([c(1,"A",A,C,1),c(2,"A",B,C,3)],END,positions=2,cost_pct="0.50")
        self.assertEqual(out["skipped"],1)
        self.assertEqual(Decimal(out["realized_pnl"]),Decimal("2.50"))
        self.assertFalse(out["actual_costs"])

    def test_invalid_chronology_and_duplicates(self):
        with self.assertRaises(ValueError):
            simulate([c(1,"A",B,A,1)],END)
        with self.assertRaises(ValueError):
            simulate([c(1,"A",A),c(1,"B",B)],END)

    def test_cutoff_excludes_future_outcomes(self):
        out=simulate([c(1,"A",A,"2026-11-02T12:00:00Z",50)], END)
        self.assertEqual(out["settled"],0)
        self.assertIsNone(out["total_return_pct"])

    def test_no_negative_cash(self):
        out=simulate([c(1,"A",A,B,-100),c(2,"B",C,"2026-10-02T12:00:00Z",10)],END,positions=1)
        self.assertEqual(Decimal(out["cash"]),0)
        self.assertEqual(out["entries"],1)
