"""A fully reconciled external reset may free a slot, never adopt holdings."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import sqlite3
import unittest

from backend.stock_ownership import (
    init_stock_ownership, reconcile_stock_intents, reserve_stock_purchase,
    verified_stock_holding,
)


class ExternalResetTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=tmp.name+"/test.db"
        self.account=SimpleNamespace(id="fixture-account")
        self.positions=[]
        self.open=[]
        self.history=[]
        self.details={}
        self.activities=[]
        self.raw_details={}
        self.broker=SimpleNamespace(get_account=lambda:self.account,
            get_all_positions=lambda:self.positions,
            get_order_by_client_id=lambda cid:self.details[cid],
            get=self.get)
        with closing(self.connect()) as conn,conn:
            init_stock_ownership(conn)
        self.original=reserve_stock_purchase(self.connect,self.broker,"SPCX","63.74",self.account.id)
        at=datetime.now(timezone.utc)
        self.add(self.original,"original","buy","0.404593791",at,notional="63.74")
        self.add("external-buy","extra","buy","2.807507123",at+timedelta(seconds=5))
        self.add("manual-sell","close","sell","3.212100914",at+timedelta(seconds=10))

    def connect(self):
        return sqlite3.connect(self.path)

    def get(self,path,data):
        if path=="/orders:by_client_order_id":
            return self.raw_details.get(data["client_order_id"])
        if path=="/account/activities":
            return self.activities
        return self.open if data["status"]=="open" else self.history

    def add(self,cid,oid,side,qty,at,notional=None,status="filled"):
        fill_at=at+timedelta(seconds=1)
        order=SimpleNamespace(id=oid,client_order_id=cid,symbol="SPCX",side=side,
            status=status,filled_qty=qty,created_at=at,filled_at=fill_at,notional=notional)
        self.details[cid]=order
        self.history.append(dict(id=oid,client_order_id=cid,symbol="SPCX",side=side,
            status=status,filled_qty=qty,created_at=at.isoformat(),filled_at=fill_at.isoformat()))

    def reserve(self):
        return reserve_stock_purchase(self.connect,self.broker,"AMD","50",self.account.id,
            check_capacity=lambda:True,allow_verified_holdings=True)

    def assert_blocked(self):
        with self.assertRaises(ValueError):
            self.reserve()
        with closing(self.connect()) as conn:
            self.assertEqual(conn.execute("SELECT client_order_id FROM stock_ownership_intents").fetchall(),
                             [(self.original,)])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM stock_ownership_resolutions").fetchone()[0],0)

    def test_mixed_external_round_trip_resolved_flat_no_ownership(self):
        self.assertIsNone(verified_stock_holding(self.connect,self.broker,"SPCX"))
        audit=reconcile_stock_intents(self.connect,self.broker,self.account)
        self.assertEqual(audit["resolvedFlat"],1)
        self.assertEqual(audit["verifiedHeld"],0)
        new=self.reserve()
        with closing(self.connect()) as conn:
            archived=json.loads(conn.execute("SELECT evidence FROM stock_ownership_resolutions WHERE client_order_id=?",
                (self.original,)).fetchone()[0])
            self.assertEqual(archived["method"],"terminal_external_flat_order_history")
            self.assertFalse(archived["ownershipGranted"])
            self.assertEqual(conn.execute("SELECT symbol,client_order_id FROM stock_ownership_intents").fetchall(),
                             [("AMD",new)])

    def test_simple_manual_close(self):
        del self.details["external-buy"]
        self.history.pop(1)
        self.details["manual-sell"].filled_qty="0.404593791"
        self.history[-1]["filled_qty"]="0.404593791"
        self.assertTrue(self.reserve())

    def test_mixed_position_still_held_never_adopted(self):
        self.positions=[SimpleNamespace(symbol="SPCX",qty="3.212100914")]
        self.assertIsNone(verified_stock_holding(self.connect,self.broker,"SPCX"))
        self.assert_blocked()

    def test_open_order(self):
        self.open=[dict(id="pending",symbol="SPCX")]
        self.assert_blocked()

    def test_inconsistent_fill_quantity(self):
        self.history[-1]["filled_qty"]="3.212100913"
        self.assert_blocked()

    def test_rounded_flat_not_enough(self):
        self.history[-1]["filled_qty"]=self.details["manual-sell"].filled_qty="3.212100913"
        self.assert_blocked()

    def test_raw_detail_confirms_sdk_timestamp_normalization(self):
        self.raw_details["external-buy"]=dict(self.history[1])
        self.details["external-buy"].created_at+=timedelta(microseconds=1)
        self.assertTrue(self.reserve())

    def test_raw_detail_still_disagrees_on_quantity(self):
        self.raw_details["external-buy"]=dict(self.history[1],filled_qty="2.807507122")
        self.details["external-buy"].filled_qty="2.807507122"
        self.assert_blocked()

    def test_dual_broker_timestamps_differ_but_both_sequences_exactly_close(self):
        detail=self.details["external-buy"]
        detail.created_at+=timedelta(milliseconds=10)
        detail.filled_at+=timedelta(milliseconds=10)
        self.raw_details["external-buy"]=dict(self.history[1],
            created_at=detail.created_at.isoformat(),filled_at=detail.filled_at.isoformat())
        self.assertTrue(self.reserve())
        with closing(self.connect()) as conn:
            evidence=json.loads(conn.execute("SELECT evidence FROM stock_ownership_resolutions WHERE client_order_id=?",(self.original,)).fetchone()[0])
            self.assertEqual(len(evidence["timestampDisagreements"]),1)
            self.assertFalse(evidence["ownershipGranted"])

    def test_dual_timeline_must_not_reorder_execution(self):
        detail=self.details["external-buy"]
        detail.created_at+=timedelta(seconds=20)
        detail.filled_at+=timedelta(seconds=20)
        self.raw_details["external-buy"]=dict(self.history[1],
            created_at=detail.created_at.isoformat(),filled_at=detail.filled_at.isoformat())
        self.assert_blocked()

    def test_dual_detail_must_be_after_reservation(self):
        detail=self.details["external-buy"]
        detail.created_at-=timedelta(days=1)
        detail.filled_at-=timedelta(days=1)
        self.raw_details["external-buy"]=dict(self.history[1],
            created_at=detail.created_at.isoformat(),filled_at=detail.filled_at.isoformat())
        self.assert_blocked()

    def test_wrong_account(self):
        self.account.id="wrong"
        self.assert_blocked()

    def test_missing_original(self):
        self.history.pop(0)
        self.assert_blocked()

    def test_missing_external_buy(self):
        self.history.pop(1)
        self.assert_blocked()

    def test_incomplete_order_history(self):
        self.history*=167
        self.assert_blocked()

    def test_nonterminal_order(self):
        self.history[-1]["status"]=self.details["manual-sell"].status="partially_filled"
        self.assert_blocked()

    def test_terminal_partial_fill(self):
        self.history[-1]["status"]=self.details["manual-sell"].status="canceled"
        self.assert_blocked()

    def test_another_bot_order(self):
        self.details["tradebot-stock-unknown"]=self.details.pop("external-buy")
        self.details["tradebot-stock-unknown"].client_order_id="tradebot-stock-unknown"
        self.history[1]["client_order_id"]="tradebot-stock-unknown"
        self.assert_blocked()

    def test_unverified_execution_time(self):
        self.history[-1]["filled_at"]=self.history[0]["filled_at"]
        self.assert_blocked()

    def test_duplicate_order(self):
        self.history.append(dict(self.history[-1]))
        self.assert_blocked()

    def test_pending_exit_ledger(self):
        with closing(self.connect()) as conn,conn:
            conn.execute("INSERT INTO stock_exit_intents(client_id,symbol,buy_id,account_id,starting_qty,qty,reason,created) VALUES(?,?,?,?,?,?,?,?)",
                ("pending","SPCX",self.original,self.account.id,"0.404593791","0.404593791","profit",datetime.now(timezone.utc).isoformat()))
        self.assert_blocked()


if __name__=="__main__":
    unittest.main()
