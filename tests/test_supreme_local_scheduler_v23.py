import unittest
from datetime import timedelta
from unittest.mock import Mock,patch
from backend.supreme import local_scheduler_v23 as s
from backend.supreme import prospective_capture_v22 as r

class LocalSchedulerTests(unittest.TestCase):
    def test_schedule_exact(self):
        entries=s.phases()
        self.assertEqual(len(entries),190)
        self.assertEqual(len(set(entries)),190)
        self.assertTrue(all(r.scheduled(a)==(t,p) for a,t,p in entries))
        report=s.schedule_report()
        self.assertEqual(report["first_utc"],"2027-01-04T15:03:20+00:00")
        self.assertEqual(report["last_utc"],"2027-01-29T19:34:20+00:00")
    def test_missed_windows_skipped(self):
        last=s.phases()[-1]
        launch=Mock(return_value=0)
        result=s.run(clock=lambda:last[0],sleep=Mock(),launch=launch)
        self.assertEqual(result,dict(launched=1,expired=189,failed=0))
        launch.assert_called_once()
    def test_all_expired_no_network(self):
        launch=Mock()
        result=s.run(clock=lambda:s.phases()[-1][0]+timedelta(minutes=5),sleep=Mock(),launch=launch)
        self.assertEqual(result["expired"],190);launch.assert_not_called()
    def test_failed_phase_not_retried(self):
        last=s.phases()[-1];launch=Mock(return_value=1)
        result=s.run(clock=lambda:last[0],sleep=Mock(),launch=launch)
        self.assertEqual(result["failed"],1);launch.assert_called_once()
    def test_preflight_missing_secret_no_connection(self):
        with patch.dict(s.os.environ,{},clear=True),patch.object(r,"connect") as connect:
            self.assertFalse(s.preflight()["ready"]);connect.assert_not_called()
    def test_pre_january_run_is_locked(self):
        with patch.object(s.c,"now",return_value=s.phases()[0][0]-timedelta(days=10)),patch("sys.argv",["x","--run"]),patch.object(s,"preflight") as preflight:
            with self.assertRaises(SystemExit):s.main()
            preflight.assert_not_called()
