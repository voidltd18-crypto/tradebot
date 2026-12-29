"""Exercise the real order gateway with fake broker/data, never real money."""
import ast
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from backend.stock_health_exit import (
    HEALTH_EXIT_REASON, EMERGENCY_EXIT_REASON, loss_exit_signal, loss_limit_price,
    after_verified_buy, health_exit_settings,
)
from backend.stock_buy_risk import ROUND_TRIP_COST_ALLOWANCE


class GatewayTests(TestCase):
    def setUp(self):
        self.orders=[];self.reserved=[];self.aborted=[]
        self.now=datetime.now(timezone.utc)
        self.health={"confirmed":True,"barAt":self.now.isoformat(),
                     "firstCheckAt":(self.now-timedelta(minutes=5)).isoformat(),
                     "support":98,"close":95,"signals":["trend","relative weakness","volume"]}
        self.quotes=[{"bid":94.99,"ask":95,"timestamp":self.now.isoformat()}]
        self.mode=health_exit_settings("confirmed")
        self.buy=SimpleNamespace(client_order_id="BUY-TEST",filled_at=self.now-timedelta(minutes=30))
        broker=SimpleNamespace(
            get_clock=lambda:SimpleNamespace(is_open=True),
            get_asset=lambda s:SimpleNamespace(asset_class="us_equity"),
            get_order_by_client_id=lambda k:self.buy,
            submit_order=self.submit,
        )
        def reserve(*args):
            self.reserved.append(args[-1]);return "tradebot-exit-test"
        def abort(*args):self.aborted.append(args[-1]);return True
        def get_quote(*args,**kwargs):
            return self.quotes.pop(0) if len(self.quotes)>1 else self.quotes[0]
        self.env=dict(
            Decimal=Decimal,ROUND_CEILING=ROUND_CEILING,ROUND_DOWN=ROUND_DOWN,
            ROUND_TRIP_COST_ALLOWANCE=ROUND_TRIP_COST_ALLOWANCE,
            ReadOnlyTradingClient=type("ReadOnlyTradingClient",(),{}),bot_enabled=True,emergency_stop=False,
            STOCK_HEALTH_EXIT_SETTINGS=self.mode,LIVE_STOCK_TRIAL=True,SMART_PORTFOLIO=object(),
            HEALTH_EXIT_REASON=HEALTH_EXIT_REASON,EMERGENCY_EXIT_REASON=EMERGENCY_EXIT_REASON,
            loss_exit_signal=loss_exit_signal,loss_limit_price=loss_limit_price,after_verified_buy=after_verified_buy,
            current_stock_health=lambda s:self.health,trading_client=broker,
            verified_stock_holding=lambda *a:(Decimal("1"),"BUY-TEST"),
            verified_stock_quantity=lambda *a:Decimal("1"),db_connect=lambda:None,
            stock_account=lambda *a:None,has_open_order=lambda *a:False,
            sellable_stock_quantity=lambda *a:Decimal("1"),
            stock_position=lambda *a:SimpleNamespace(qty="1",avg_entry_price="100"),
            get_quote=get_quote,BrokerStateUnverified=type("BrokerStateUnverified",(Exception,),{}),
            reserve_exit=reserve,abort_unsubmitted_exit=abort,emergency_latched=lambda *a:False,
            LimitOrderRequest=lambda **kw:kw,OrderSide=SimpleNamespace(SELL="sell"),
            TimeInForce=SimpleNamespace(DAY="day"),register_pending_sell_order=lambda *a:True,
            today_str=lambda:"TEST",now_time=lambda:"TEST",money_gbp=lambda n:n,
            trade_events=[],lock_symbol_until_tomorrow=lambda s:None,notify=lambda s:None,
        )
        source=Path("backend/legacy/monolith.py").read_text()
        func=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=="market_sell_qty")
        exec(compile(ast.Module(body=[func],type_ignores=[]),"<sell-gateway-fixture>","exec"),self.env)
    def submit(self,order):
        self.orders.append(order)
        return SimpleNamespace(id="fake-order",status="pending_new")
    def run_exit(self,reason=HEALTH_EXIT_REASON):
        return self.env["market_sell_qty"]("TEST",1,entry=100,price=95,reason=reason)
    def test_confirmed_health_submission_uses_existing_limit_and_reservation(self):
        self.assertTrue(self.run_exit()["ok"]);self.assertEqual(len(self.orders),1)
        self.assertEqual(self.orders[0]["limit_price"],94.99)
        self.assertEqual(self.orders[0]["client_order_id"],"tradebot-exit-test")
        self.assertEqual(self.reserved,[HEALTH_EXIT_REASON])
        self.assertEqual(self.env["trade_events"][0]["accountingStatus"],"PENDING_FILL_RECONCILIATION")
    def test_disabled_unowned_manual_changed_or_missing_confirmation_never_submits(self):
        for key,value in [("STOCK_HEALTH_EXIT_SETTINGS",health_exit_settings("disabled")),
                          ("verified_stock_holding",lambda *a:None),
                          ("has_open_order",lambda *a:True),
                          ("sellable_stock_quantity",lambda *a:Decimal(".5")),
                          ("stock_position",lambda *a:SimpleNamespace(qty="2",avg_entry_price="100")),
                          ("current_stock_health",lambda s:{"confirmed":False})]:
            old=self.env[key];self.env[key]=value
            self.assertFalse(self.run_exit()["ok"],key);self.assertEqual(self.orders,[])
            self.env[key]=old
    def test_recovery_before_post_releases_only_unsent_intent(self):
        self.quotes.append({"bid":99,"ask":99.05,"timestamp":self.now.isoformat()})
        self.assertFalse(self.run_exit()["ok"]);self.assertEqual(self.orders,[])
        self.assertEqual(self.aborted,["tradebot-exit-test"])
    def test_pre_purchase_health_evidence_blocks(self):
        self.buy.filled_at=self.now
        self.assertFalse(self.run_exit()["ok"]);self.assertEqual(self.orders,[])
    def test_profit_floor_still_enforced_for_all_other_reasons(self):
        self.assertFalse(self.run_exit("SMART PORTFOLIO PROFIT TARGET")["ok"])
        self.assertFalse(self.run_exit("FAST EXIT STOP LOSS")["ok"])
        self.assertEqual(self.orders,[])
        self.quotes=[{"bid":103,"ask":103.01,"timestamp":self.now.isoformat()}]
        self.assertTrue(self.run_exit("SMART PORTFOLIO PROFIT TARGET")["ok"])
        self.assertEqual(self.orders[0]["limit_price"],102.3)
    def test_fixed_loss_trigger_only_if_explicitly_enabled(self):
        self.health={}
        self.assertFalse(self.run_exit(EMERGENCY_EXIT_REASON)["ok"])
        self.env["STOCK_HEALTH_EXIT_SETTINGS"]=health_exit_settings("confirmed_stop_5")
        self.assertTrue(self.run_exit(EMERGENCY_EXIT_REASON)["ok"])
        self.assertEqual(len(self.orders),1)
