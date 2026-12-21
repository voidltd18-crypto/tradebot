import unittest
from datetime import date
from unittest.mock import patch
from backend.supreme import prospective_runner_v21 as r

class RunnerTests(unittest.TestCase):
    def test_no_run_outside_day(self):
        with patch.object(r.capture,"now",return_value=r.capture.slots(date(2027,1,4))[0]),patch.object(r.capture,"run_day") as run:
            with self.assertRaises(RuntimeError):r.run(date(2027,1,5),"/tmp")
            run.assert_not_called()
    def test_ephemeral_refused(self):
        self.assertTrue(r.readiness("/tmp")["known_ephemeral_path"])
    def test_restart_bounded(self):
        day=date(2027,1,4)
        with patch.object(r.capture,"now",return_value=r.capture.slots(day)[0]),patch.object(r,"readiness",return_value=dict(private_archive_path_exists=True,archive_writable=True,known_ephemeral_path=False,private_archive_permissions=True,existing_credentials_present=True)),patch.object(r.capture,"run_day",side_effect=[OSError(),None]) as run,patch.object(r.capture,"audit_folder",return_value={"partial":1}):
            self.assertEqual(r.run(day,"/research"),{"partial":1})
            self.assertEqual(run.call_count,2)
