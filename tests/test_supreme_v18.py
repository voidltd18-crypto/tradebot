import unittest
import importlib.util
import tempfile
from pathlib import Path
from datetime import date
import json,zipfile
from backend.supreme import broker_v18 as b, model_v18 as m
SPEC=importlib.util.spec_from_file_location("history_v18",Path(__file__).resolve().parents[1]/"scripts/supreme_history_v18.py")
h=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(h)

class BrokerTests(unittest.TestCase):
    def activity(self,**kw):
        x=dict(execution_id="private-exec",order_id="private-order",symbol="ABC",side="buy",qty="2",price="10",
               gross_amount="20",net_amount="20",trade_date="2026-04-14",executed_at="2026-04-14T10:00:00-04:00",
               status="executed",asset_type="E",fees=[])
        x.update(kw);return x
    def run_archive(self,rows,fees=()):
        doc=dict(account_no="private-account",account_name="private-name",currency="USD",creation_date="2026-04-14",
                 trade_activities=rows,fee_activities=fees)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"x.zip"
            with zipfile.ZipFile(p,"w") as z:z.writestr("one.json",json.dumps(doc))
            return b.audit(p)
    def test_duplicate_and_privacy(self):
        x=self.activity();r=self.run_archive([x,x])
        self.assertEqual(r["metrics"]["duplicate_execution_rows"],1)
        self.assertEqual(r["fills"][0][0],b.digest("private-exec"))
        self.assertNotIn("private-",json.dumps(r))
    def test_conflicting_id(self):
        with self.assertRaises(ValueError):self.run_archive([self.activity(),self.activity(price="11")])
    def test_correction(self):
        x=self.activity();c=self.activity(status="canceled",qty="-2",gross_amount="-20",net_amount="-20")
        y=self.activity(price="11",gross_amount="22",net_amount="22")
        self.assertEqual(self.run_archive([x,c,y])["metrics"]["canceled_pairs"],1)
    def test_fifo_partial(self):
        x=self.activity();y=self.activity(execution_id="sell",order_id="sellord",side="sell",qty="-3",price="12",
                gross_amount="-36",net_amount="-36",executed_at="2026-04-14T11:00:00-04:00")
        r=self.run_archive([x,y])["metrics"]["fifo"]
        self.assertEqual(r["conditional_gross_pnl_usd"],"4.00")
        self.assertEqual(r["unmatched_sell_proceeds_usd"],"12.00")
        self.assertFalse(r["verified_realized_pnl"])
    def test_fee_date_and_scope(self):
        f=dict(status="executed",entry_type="FEE",gross_amount="0.03",description="REG fee for proceeds 2026-04-14")
        r=self.run_archive([self.activity()],[f,dict(f,description="REG fee for proceeds 2026-07-01")])
        self.assertEqual(r["metrics"]["fee_rows"],1)

class HistoryTests(unittest.TestCase):
    def bar(self):
        return dict(t="2026-04-01T13:30:00Z",o=10,h=11,l=9,c=10,v=100)
    def test_page_and_bounds(self):
        replies=iter([dict(bars={"SPY":[self.bar()]},next_page_token="next"),dict(bars={"QQQ":[self.bar()]})])
        r,n=h.collect_day(date(2026,4,1),lambda _:next(replies),lambda _:None)
        self.assertEqual((len(r),n),(2,2))
        with self.assertRaises(ValueError):h.day_bounds(date(2026,11,1))
    def test_duplicate_pages_refused(self):
        with self.assertRaises(ValueError):
            h.collect_day(date(2026,4,1),lambda _:dict(bars={"SPY":[self.bar()]},next_page_token="repeat"),lambda _:None)
    def test_wrong_date(self):
        with self.assertRaises(ValueError):h.validate("SPY",dict(self.bar(),t="2026-07-01T13:30:00Z"),date(2026,4,1))
    def test_import_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);row=h.validate("SPY",self.bar(),date(2026,4,1))
            h.generate_import(p,dict(sha256="a"*64,rows=1),[row])
            s=(p/"import.sql").read_text()
            self.assertIn("\\."+chr(10),s)
            self.assertIn("current_database()<>'supreme_research'",s)
    def test_checkpoint_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"day.csv";r=h.validate("SPY",self.bar(),date(2026,4,1))
            h.atomic_csv(p,[r]);meta=dict(sha256=h.hashlib.sha256(p.read_bytes()).hexdigest(),rows=1,symbols={"SPY":1})
            self.assertEqual(h.verify_day(p,meta,date(2026,4,1)),[r])
            p.write_text("tampered")
            with self.assertRaises(ValueError):h.verify_day(p,meta,date(2026,4,1))
    def test_missing_benchmarks(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):h.run(tmp,lambda _:dict(bars={}),lambda _:None)
            self.assertFalse((Path(tmp)/"import.sql").exists())

class FrozenTests(unittest.TestCase):
    def test_sql_dates(self):
        for a,c in zip([m.START,*m.FOLDS[:2]],m.FOLDS):
            sql=m.sql(a,c,"a"*64)
            self.assertIn(str(a),sql);self.assertIn(str(c),sql);self.assertIn(m.TABLE,sql)
            self.assertIn("('SPY'),('QQQ')",sql)
            self.assertNotIn("2026-11",sql)
        with self.assertRaises(ValueError):m.sql(date(2026,11,1),date(2026,12,1),"a"*64)
    def test_incomplete_grid(self):
        with self.assertRaises(ValueError):m.prepare([])
    def test_benchmark_no_future(self):
        def row(t,s):
            return [t.isoformat(),s,15,15,"11","10.5","10","10","9.5","12","9","500","400","100000","11","12"]
        rows=[row(t,s) for t,s in m.grid()]
        first=m.prepare(rows)
        for r in rows:
            if r[1] in m.BENCHMARKS:r[-1]="1"
        self.assertEqual(first,m.prepare(rows))
        self.assertTrue(first[0]["both_benchmarks_up"])
