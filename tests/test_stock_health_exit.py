from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase
from backend.stock_health_exit import technical_health, loss_exit_signal, loss_limit_price, HEALTH_EXIT_REASON, EMERGENCY_EXIT_REASON

NOW = datetime(2026, 1, 5, 15, 10, 30, tzinfo=timezone.utc)
START = datetime(2026, 1, 5, 14, 35, tzinfo=timezone.utc)

def minutes(windows):
    out = []
    for i, (o,h,l,c,v) in enumerate(windows):
        for j in range(5):
            out.append(dict(timestamp=START+timedelta(minutes=i*5+j),open=o,high=h,low=l,close=c,volume=v))
    return out

BASE = [(100,101,99.8,100.5,100), (100.5,101.2,100,101,100),
        (101,101.3,100.2,100.8,100), (100.8,101,100,100.6,100),
        (100.6,100.8,100,100.2,100)]
DOWN = [(99.8,100,98,98.2,145),(98.2,98.5,96,96.5,160)]
MARKET = [(100,101,99,100,100)]*7

def quote(bid=96.45,ask=96.50,now=NOW):
    return {"bid":bid,"ask":ask,"timestamp":now.isoformat()}

class HealthExitTest(TestCase):
    def decision(self,bars=None,benchmark=None,now=NOW):
        return technical_health(minutes(BASE+DOWN) if bars is None else bars,
                                minutes(MARKET) if benchmark is None else benchmark, now)
    def test_consecutive_confirmed_breakdown(self):
        h=self.decision()
        self.assertTrue(h["confirmed"])
        self.assertEqual(len(h["signals"]),3)
        result=loss_exit_signal(symbol="TEST",entry=100,quote=quote(),health=h,now=NOW)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["reason"],HEALTH_EXIT_REASON)
        self.assertEqual(loss_limit_price(result["bid"]),Decimal("96.45"))
    def test_normal_dip_and_recovery_hold(self):
        h=self.decision(minutes(BASE+[(100,101,98,99.7,170),(99.7,101,99,100.5,160)]))
        self.assertFalse(h["confirmed"])
        self.assertFalse(loss_exit_signal(symbol="TEST",entry=100,quote=quote(),health=h,now=NOW)["eligible"])
    def test_volume_or_benchmark_confirmation_required(self):
        h=self.decision(minutes(BASE+[(99.8,100,98,98.2,100),(98.2,98.5,96,96.5,100)]))
        self.assertFalse(h["confirmed"])
        self.assertFalse(self.decision(benchmark=minutes(BASE+DOWN))["confirmed"])
    def test_missing_bar_invalid_and_stale_data_hold(self):
        self.assertFalse(self.decision(minutes(BASE+DOWN)[:-1])["confirmed"])
        self.assertFalse(self.decision(now=NOW+timedelta(minutes=10))["confirmed"])
        h=self.decision()
        for q in (quote(now=NOW-timedelta(seconds=76)),quote(95,98),quote(99,98)):
            self.assertFalse(loss_exit_signal(symbol="TEST",entry=100,quote=q,health=h,now=NOW)["eligible"])
    def test_rebound_and_profit_hold(self):
        h=self.decision()
        for q in (quote(99.9,100),quote(97.9,98)):
            self.assertFalse(loss_exit_signal(symbol="TEST",entry=100,quote=q,health=h,now=NOW)["eligible"])
    def test_emergency_trigger_requires_explicit_configuration(self):
        for p in (None,5,8):
            self.assertFalse(loss_exit_signal(symbol="TEST",entry=100,quote=quote(),health=None,emergency_pct=p,now=NOW)["eligible"])
        result=loss_exit_signal(symbol="TEST",entry=100,quote=quote(),health=None,emergency_pct=3,now=NOW)
        self.assertTrue(result["eligible"]);self.assertEqual(result["reason"],EMERGENCY_EXIT_REASON)
    def test_limit_rounding_and_malformed(self):
        self.assertEqual(loss_limit_price(10.129),Decimal("10.12"));self.assertEqual(loss_limit_price(.45329),Decimal(".4532"))
        self.assertIsNone(loss_limit_price("NaN"))

    def test_settings_opt_in_and_post_fill_confirmation(self):
        from backend.stock_health_exit import health_exit_settings, after_verified_buy
        self.assertEqual(health_exit_settings("disabled"), {"enabled":False,"emergencyPct":None})
        self.assertEqual(health_exit_settings("confirmed"), {"enabled":True,"emergencyPct":None})
        self.assertEqual(health_exit_settings("confirmed_stop_5"), {"enabled":True,"emergencyPct":5})
        self.assertFalse(health_exit_settings("yes")["enabled"])
        h=self.decision()
        self.assertTrue(after_verified_buy(h,START))
        self.assertFalse(after_verified_buy(h,NOW))
        self.assertFalse(after_verified_buy(h,None))
