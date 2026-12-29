"""Corroborate sparse IEX observations without inventing price/volume."""
from datetime import timedelta
from unittest import TestCase
from backend.stock_health_exit import technical_health, loss_exit_signal, after_verified_buy
from test_stock_health_exit import NOW, START, BASE, DOWN, MARKET, minutes, quote


def fixtures(windows, sparse=False):
    rows=minutes(windows)
    observed, native=[],[]
    for i in range(7):
        block=rows[i*5:(i+1)*5]
        if sparse:
            block=[r for j,r in enumerate(block) if j!=2]
        observed.extend(block)
        native.append(dict(timestamp=START+timedelta(minutes=i*5),
            open=block[0]["open"], high=max(x["high"] for x in block),
            low=min(x["low"] for x in block), close=block[-1]["close"],
            volume=sum(x["volume"] for x in block)))
    return observed,native


class NativeHealthTests(TestCase):
    def setUp(self):
        self.minutes,self.bars=fixtures(BASE+DOWN,True)
        self.benchmark,self.market=fixtures(MARKET)
    def check(self, **kwargs):
        return technical_health(self.minutes,self.benchmark,NOW,
            native_bars=self.bars,native_benchmark=self.market,**kwargs)
    def test_sparse_without_native_blocked(self):
        self.assertEqual(technical_health(self.minutes,self.benchmark,NOW)["state"],"UNVERIFIED")
    def test_native_ohlcv_matching_actual_sparse_observations(self):
        health=self.check()
        self.assertEqual(health["source"],"corroborated_native_5min")
        self.assertTrue(health["confirmed"])
        self.assertEqual(len(health["missingStockWindows"]),7)
        self.assertTrue(after_verified_buy(health,START))
        self.assertFalse(after_verified_buy(health,NOW))
        self.assertTrue(loss_exit_signal(symbol="TEST",entry=100,quote=quote(),health=health,now=NOW)["eligible"])
    def test_missing_native_window(self):
        self.bars.pop()
        self.assertFalse(self.check()["confirmed"])
    def test_unobserved_entire_window(self):
        self.minutes=self.minutes[4:]
        self.assertFalse(self.check()["confirmed"])
    def test_native_disagrees_with_minute_volume(self):
        self.bars[-1]["volume"]+=1
        self.assertEqual(self.check()["state"],"UNVERIFIED")
    def test_native_disagrees_with_minute_price(self):
        self.bars[-1]["low"]-=.01
        self.assertEqual(self.check()["state"],"UNVERIFIED")
    def test_benchmark_disagrees(self):
        self.market[-1]["volume"]+=1
        self.assertEqual(self.check()["state"],"UNVERIFIED")
    def test_duplicate_native_conflicts(self):
        self.bars.append(dict(self.bars[-1],volume=5))
        self.assertEqual(self.check()["state"],"UNVERIFIED")
    def test_duplicate_minute_conflicts(self):
        self.minutes.append(dict(self.minutes[-1],volume=5))
        self.assertEqual(self.check()["state"],"UNVERIFIED")
    def test_invalid_minute(self):
        self.minutes[-1]["volume"]=0
        self.assertEqual(self.check()["state"],"UNVERIFIED")
    def test_missing_latest_native_without_retreat(self):
        self.bars[-1]["timestamp"]-=timedelta(minutes=35)
        self.assertEqual(self.check()["state"],"UNVERIFIED")
    def test_recovery_not_loss_exit(self):
        self.minutes,self.bars=fixtures(BASE+[(100,101,98,99.7,170),(99.7,101,99,100.5,160)],True)
        h=self.check()
        self.assertEqual(h["source"],"corroborated_native_5min")
        self.assertFalse(h["confirmed"])
    def test_full_minute_path_unchanged(self):
        self.minutes,self.bars=fixtures(BASE+DOWN)
        h=self.check()
        self.assertEqual(h["source"],"complete_minute_windows")
        self.assertTrue(h["confirmed"])
    def test_native_does_not_bypass_quote_gate(self):
        h=self.check()
        self.assertFalse(loss_exit_signal(symbol="TEST",entry=100,quote=quote(now=NOW-timedelta(seconds=76)),health=h,now=NOW)["eligible"])
