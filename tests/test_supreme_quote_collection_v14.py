import importlib.util
from pathlib import Path
import tempfile,unittest,json,contextlib,io
from datetime import timedelta
spec=importlib.util.spec_from_file_location("v14",Path(__file__).resolve().parents[1]/"scripts/supreme_quote_collection_v14.py")
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)

class Collector(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(len(v.targets()),540)
        self.assertEqual(len(v.PLAN),180)
        self.assertEqual(v.digest(v.PLAN),v.PLAN_SHA)
    def test_invalid_quotes(self):
        sym,at=next(iter(v.targets().values()))
        q=dict(t=at.isoformat(),bp="100",ap="99",bs="10",**{"as":"10"})
        self.assertEqual(v.parse({"quotes":{sym:[q]}},sym,at),{"status":"invalid"})
        q["t"]=(at+timedelta(seconds=1)).isoformat()
        with self.assertRaises(ValueError):v.parse({"quotes":{sym:[q]}},sym,at)
    def test_mock_checkpoint_and_sql(self):
        with tempfile.TemporaryDirectory() as folder,contextlib.redirect_stdout(io.StringIO()):
            calls=[]
            def get(sym,at):
                calls.append((sym,at))
                return {"status":"missing"}
            v.run(folder,get,lambda _:None)
            self.assertEqual(len(calls),540)
            v.run(folder,get,lambda _:None)
            self.assertEqual(len(calls),540)
            e=json.loads((Path(folder)/"evidence.json").read_text())
            self.assertEqual(v.digest(e["quotes"]),e["evidence_sha256"])
            sql=(Path(folder)/"import.sql").read_text()
            self.assertIn("current_database() <> 'supreme_research'",sql)
            self.assertIn("Evidence conflict",sql)
