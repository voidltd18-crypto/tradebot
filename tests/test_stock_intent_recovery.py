"""A completed bot round trip must not block the next qualified purchase."""
import json
from contextlib import closing
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from tempfile import TemporaryDirectory

from backend.stock_ownership import (
    abort_unsubmitted_purchase, init_stock_ownership, reconcile_stock_intents,
    reserve_stock_purchase,
)


class TerminalIntentRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name + "/test.db"
        self.account = SimpleNamespace(id="fixture-account")
        self.positions, self.open_orders, self.history = [], [], []
        self.orders = {}
        self.broker = SimpleNamespace(get_account=lambda: self.account,
            get_all_positions=lambda: self.positions,
            get_order_by_client_id=lambda cid: self.orders[cid], get=self.get)
        with closing(self.connect()) as conn, conn:
            init_stock_ownership(conn)
        self.buy_id = reserve_stock_purchase(self.connect, self.broker, "USAR", "69.39", self.account.id)
        self.qty = "10.204659782"
        buy_time = datetime.now(timezone.utc)
        exit_time = buy_time + timedelta(seconds=1)
        self.orders[self.buy_id] = SimpleNamespace(id="buy", client_order_id=self.buy_id,
            symbol="USAR", side="buy", status="filled", notional="69.39",
            filled_qty=self.qty, created_at=buy_time)
        self.orders["bot-exit"] = SimpleNamespace(id="sell", client_order_id="bot-exit",
            symbol="USAR", side="sell", status="filled", qty=self.qty,
            filled_qty=self.qty, created_at=exit_time)
        with closing(self.connect()) as conn, conn:
            conn.execute("INSERT INTO stock_exit_intents VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("bot-exit", "USAR", self.buy_id, self.account.id, self.qty, self.qty,
                "profit", exit_time.isoformat(), "sell", self.qty, "filled"))
        for order in self.orders.values():
            self.history.append(dict(id=order.id, client_order_id=order.client_order_id,
                symbol=order.symbol, side=order.side, status=order.status,
                filled_qty=order.filled_qty, created_at=order.created_at.isoformat()))

    def connect(self):
        return sqlite3.connect(self.path)

    def get(self, path, data):
        if path == "/account/activities":
            return []  # activity report unavailable/incomplete
        return self.open_orders if data.get("status") == "open" else self.history

    def reserve(self):
        return reserve_stock_purchase(self.connect, self.broker, "AMD", "50.00", self.account.id,
            check_capacity=lambda: True, allow_verified_holdings=True)

    def assert_blocked(self):
        with self.assertRaises(ValueError):
            self.reserve()
        with closing(self.connect()) as conn, conn:
            self.assertEqual(conn.execute("SELECT client_order_id FROM stock_ownership_intents").fetchall(),
                             [(self.buy_id,)])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM stock_ownership_resolutions").fetchone()[0], 0)

    def test_round_trip_verified_and_archived_only_on_reservation(self):
        audit = reconcile_stock_intents(self.connect, self.broker, self.account)
        self.assertEqual(audit["resolvedFlat"], 1)
        with closing(self.connect()) as conn, conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM stock_ownership_intents").fetchone()[0], 1)
        replacement = self.reserve()
        with closing(self.connect()) as conn, conn:
            self.assertEqual(conn.execute("SELECT symbol,client_order_id FROM stock_ownership_intents").fetchall(),
                             [("AMD", replacement)])
            evidence = json.loads(conn.execute("SELECT evidence FROM stock_ownership_resolutions WHERE client_order_id=?",
                                              (self.buy_id,)).fetchone()[0])
            self.assertEqual(evidence["method"], "terminal_bot_buy_and_exit_order_history")

    def test_missing_order(self):
        self.history.pop()
        self.assert_blocked()

    def test_nonterminal_order(self):
        self.history[1]["status"] = "partially_filled"
        self.assert_blocked()

    def test_manual_fill(self):
        self.history.append(dict(self.history[0], id="manual", client_order_id="manual-order"))
        self.assert_blocked()

    def test_mismatched_quantity(self):
        self.history[1]["filled_qty"] = "10.204659781"
        self.assert_blocked()

    def test_wrong_account(self):
        self.account.id = "different-account"
        self.assert_blocked()

    def test_position_not_flat(self):
        self.positions.append(SimpleNamespace(symbol="USAR", qty="0.000000001"))
        self.assert_blocked()

    def test_open_order(self):
        self.open_orders.append(dict(id="another-order", symbol="USAR"))
        self.assert_blocked()

    def test_incomplete_history(self):
        self.history *= 250
        self.assert_blocked()

    def test_unresolved_exit(self):
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE stock_exit_intents SET terminal_status=NULL")
        self.assert_blocked()

    def test_no_linked_exit(self):
        with closing(self.connect()) as conn, conn:
            conn.execute("DELETE FROM stock_exit_intents")
        self.assert_blocked()

    def test_abort_pre_post_archives_only_exact_reservation(self):
        other = self.reserve()
        self.assertTrue(abort_unsubmitted_purchase(self.connect, other))
        self.assertFalse(abort_unsubmitted_purchase(self.connect, other))
        with closing(self.connect()) as conn, conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM stock_ownership_intents").fetchone()[0], 0)
            evidence = json.loads(conn.execute("SELECT evidence FROM stock_ownership_resolutions WHERE client_order_id=?",
                                              (other,)).fetchone()[0])
            self.assertEqual(evidence["method"], "never_submitted")


if __name__ == "__main__":
    unittest.main()
