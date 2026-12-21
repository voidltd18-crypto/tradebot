from datetime import date,timedelta
import unittest
from backend.supreme import breakout_v13 as b

def fixture():
    t=next(b.grid())[0]
    rows=[]
    for i,s in enumerate(sorted(b.v10.SYMBOLS)):
        # One confirmed breakout; one failed breakout with higher high; controls.
        hi,cl,vol=("101","100.2","600") if i==0 else ("102","99.9","600") if i==1 else ("99.9","99.7","200")
        rows.append([t.isoformat(),s,25,6,"100","99",hi,cl,"1000",vol,"100","101","102"])
    return rows,{(t,r[1]) for r in rows}

class V13(unittest.TestCase):
    def test_new_clock_and_holdout_boundaries(self):
        assert len(set(b.grid()))==4400
        assert set(b.grid()).isdisjoint(set(b.v10.grid()))
        assert all(t.minute==35 for t,s in b.grid())
        with self.assertRaises(ValueError): b.sql(date(2026,10,31),date(2026,11,2))
        with self.assertRaises(ValueError): b.sql(date(2026,9,30),date(2026,10,2))

    def test_sql_causal_bounds(self):
        q=b.sql(date(2026,9,1),date(2026,9,8))
        assert "interval '2 minutes'" in q and "interval '32 minutes'" in q
        assert b.v10.EARLY_SHA in q and b.v10.OCT_SHA not in q
        assert "interval '31 minutes'" in q

    def test_breakout_distinguishes_failure(self):
        rows,expected=fixture()
        p=b.choose(b.prepare(rows,expected))
        assert p["confirmed"][0]["symbol"]==rows[0][1]
        assert p["failed"][0]["symbol"]==p["naive"][0]["symbol"]==rows[1][1]

    def test_selection_ignores_future_outcomes(self):
        rows,expected=fixture()
        p=b.choose(b.prepare(rows,expected))
        for r in rows:r[-3:]=[None,None,None]
        q=b.choose(b.prepare(rows,expected))
        assert {k:[r["symbol"] for r in v] for k,v in p.items()}=={k:[r["symbol"] for r in v] for k,v in q.items()}
        assert b.metrics(q["confirmed"],30)["missing_entry"]==1

    def test_missing_exit_not_excluded(self):
        rows,expected=fixture()
        rows[0][-1]=None
        p=b.choose(b.prepare(rows,expected))
        m=b.metrics(p["confirmed"],30)
        assert m["selected"]==1 and m["unresolved"]==1 and m["net"]["0.5"] is None
        assert not b.v10.qualify(m)

    def test_requires_complete_unique_grid(self):
        rows,expected=fixture()
        with self.assertRaises(ValueError):b.prepare(rows[:-1],expected)
        with self.assertRaises(ValueError):b.prepare(rows+[rows[0]],expected)

    def test_breadth_and_volume_gate(self):
        rows,expected=fixture()
        rows[0][9]="200"
        assert not b.choose(b.prepare(rows,expected))["confirmed"]
        rows,expected=fixture()
        for r in rows[2:]:r[7]="98"
        assert not b.choose(b.prepare(rows,expected))["confirmed"]

    def test_execution_lag_and_no_same_bar(self):
        rows,expected=fixture()
        r=b.choose(b.prepare(rows,expected))["confirmed"][0]
        assert b.time(r["entry_at"])-b.time(r["t"])==timedelta(minutes=1)
        assert b.time(r["exit_at30"])-b.time(r["entry_at"])==timedelta(minutes=30)
