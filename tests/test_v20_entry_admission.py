"""Offline simulations of the exact production entry and exit functions.

No live app imports, credentials, real broker, or actual orders are used.
"""
import ast
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Optional, Dict, Any
from unittest import TestCase, main
from unittest.mock import Mock, patch
import os

from backend.v20_entry_admission import (discoverable_symbols,verify_discovery_quote,
    verify_no_daily_discovery_fill,verify_discovery_asset,market_entry_batch)
from backend.stock_buy_risk import cap_stock_buy_notional, ROUND_TRIP_COST_ALLOWANCE

ROOT=Path(__file__).resolve().parents[1]
MONOLITH=ast.parse((ROOT/'backend/legacy/monolith.py').read_text())
PORTFOLIO=ast.parse((ROOT/'backend/smart_portfolio.py').read_text())
UTC=timezone.utc
NOW=datetime(2026,12,28,15,0,tzinfo=UTC)
CORE=frozenset(('AAPL','META','NVDA'))

def isolated(tree,names,env):
    body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    exec(compile(ast.Module(body=body,type_ignores=[]),'isolated_production','exec'),env)
    return env

def row(symbol,name=None,**kw):
    return {'symbol':symbol,'name':name or symbol+' Common Stock','brokerFractionable':True,'feed':'iex',
        'quoteTimestamp':NOW.isoformat(),**kw}

def snapshot(*rows,**kw):
    return {'status':'ready','session':'regular','updatedAt':NOW.isoformat(),'rows':list(rows),'entryRows':list(rows),'entryCoverageVerified':True,**kw}

def admitted(data,enabled=True,core=CORE):
    return discoverable_symbols(data,configured_symbols=core,excluded_symbols=CORE|{'MSFT','LCID'},enabled=enabled,now=NOW)

def freeze_row(symbol):
    now=datetime.now(UTC).isoformat()
    return {'symbol':symbol,'bid':41.45,'ask':41.46,'quoteTimestamp':now,'price':41.455}

class FakeBroker:
    def __init__(self):
        self.orders=[];self.fills=[];self.open=True;self.fractionable=True;self.exchange='NYSE';self.name='MP Materials Corp. Common Stock'
    def get(self,path,data):
        assert path=='/account/activities';return self.fills
    def get_asset(self,symbol):
        return NS(symbol=symbol,asset_class='us_equity',status='active',tradable=True,
                  fractionable=self.fractionable,exchange=self.exchange,name=self.name)
    def get_clock(self): return NS(is_open=self.open)
    def submit_order(self,order): self.orders.append(order); return NS(id='SIMULATED',status='accepted')


def make_scope(broker):
    account=NS(id='fake',equity=750,cash=750,buying_power=750)
    pool=NS(symbols=CORE,weight_pct=Decimal('10.5'),equity_cap=Decimal('.005'),adaptive=False,legacy_cash_limit=True)
    def reserve(db,br,sym,amount,account_id,*,check_capacity,allow_verified_holdings):
        if not check_capacity(): raise ValueError('no verified capacity')
        assert allow_verified_holdings
        return 'tradebot-stock-simulation'
    class ReadOnly: pass
    env=dict(Optional=Optional,Dict=Dict,Any=Any,Decimal=Decimal,datetime=datetime,UTC=UTC,
             TRADEBOT_STOCK_BUYS_PAUSED=False,TRADEBOT_TWO_STOCK_MODE=False,TRADEBOT_PERFORMANCE_UNIVERSE_MODE=True,
             TECH_GIANT_STOCK_ALLOWED=CORE,TECH_GIANT_STOCK_POOL=CORE|{'MSFT','ORCL'},POOL_SYMBOLS=CORE,
             BLOCKED_WEAK_TICKERS={'LCID'},os=os,SMART_PORTFOLIO=pool,
             _v20_radar_snapshot=lambda:{'status':'ready','updatedAt':datetime.now(UTC).isoformat(), 'entryCoverageVerified':True,'entryRows':[
                 {'symbol':'MP','name':'MP Materials Corp.','brokerFractionable':True,'feed':'iex','quoteTimestamp':datetime.now(UTC).isoformat()}]},
             trading_client=broker,stock_account=lambda br:account,can_buy_symbol=lambda s:(True,''),
             portfolio_quote_is_current=lambda _:True,smart_portfolio_available_cash=lambda a:Decimal('740'),
             stock_buy_stop_distance_pct=lambda s:10,cap_stock_buy_notional=cap_stock_buy_notional,
             MIN_ORDER_NOTIONAL=1,ReadOnlyTradingClient=ReadOnly,bot_enabled=True,emergency_stop=False,
             get_quote=lambda s,require_fresh: {'bid':41.45,'ask':41.46,'timestamp':datetime.now(UTC).isoformat()},
             verify_entry_slot=lambda br:True,ai_position_capacity_payload=lambda:{'availableSlots':5},
             reserve_stock_purchase=reserve,db_connect=lambda:None,MarketOrderRequest=lambda **k:k,
             OrderSide=NS(BUY='BUY'),TimeInForce=NS(DAY='DAY'),emergency_latched=lambda db:False,
             AI_RISK_ENGINE_ENABLED=False,today_str=lambda:'2026-12-28',now_time=lambda:'15:00:00',
             money_gbp=lambda v:v,trade_events=[],add_trade_history_event=lambda e:None,notify=lambda m:None,
             _number=lambda v:Decimal(str(v)),DEFAULT_WEIGHT_PCT=Decimal(2),MAX_WEIGHT_PCT=Decimal(100),CENT=Decimal('.01'),ROUND_DOWN=ROUND_DOWN)
    isolated(PORTFOLIO,{'verify_pool_entry_asset_and_session','pool_target_notional'},env)
    isolated(MONOLITH,{'v20_entry_symbols','two_stock_buy_allowed','market_buy_notional'},env)
    return env

class AdmissionTests(TestCase):
    def test_bounded_ranked_and_exclusions(self):
        data=snapshot(row('MSFT'),row('LCID'),row('QQQ','Invesco ETF'),row('BTC/USD'),row('MP'),row('USAR'),row('FANG'),row('LMT'),row('MP'))
        self.assertEqual(admitted(data),('MP','USAR','FANG','LMT'))
    def test_leveraged_product_names_and_symbols_blocked(self):
        data=snapshot(row('SQQQ','ProShares UltraPro Short QQQ'),
                      row('SOXS','Generic Common Stock'),
                      row('ZZZ','Direxion Daily Bear Shares'),
                      row('MP'),row('FANG'))
        self.assertEqual(admitted(data),('MP','FANG'))
        asset=NS(symbol='SQQQ',exchange='NYSE',name='Generic Common Stock')
        with self.assertRaises(ValueError): verify_discovery_asset(asset)
        asset=NS(symbol='ZZZ',exchange='NYSE',name='ProShares UltraPro Short QQQ')
        with self.assertRaises(ValueError): verify_discovery_asset(asset)
    def test_missing_stale_future_closed_or_empty_pool_fail_closed(self):
        good=snapshot(row('MP'))
        self.assertEqual(admitted(good,enabled=False),())
        self.assertEqual(admitted(good,core=frozenset()),())
        for result in [None, {**good,'status':'market_closed'}, {**good,'updatedAt':(NOW-timedelta(minutes=7)).isoformat()},
                       {**good,'updatedAt':(NOW+timedelta(seconds=1)).isoformat()},snapshot(row('MP',brokerFractionable=False)),
                       snapshot(row('MP',quoteTimestamp=(NOW-timedelta(minutes=8)).isoformat())),snapshot(row('MP',feed='unknown'))]:
            self.assertEqual(admitted(result),())
    def test_unified_market_batch_has_no_core_reserved_slot_or_fallback(self):
        rows = [row('MP'), row('AMD'), row('FANG')]
        data = snapshot(*rows)
        batch = market_entry_batch(data, configured_symbols={'AMD'}, excluded_symbols={'MSFT'}, enabled=True, now=NOW)
        self.assertEqual(batch, (NOW.isoformat(), ('MP','AMD','FANG')))
        for invalid in [None, {**data,'entryCoverageVerified':False},
                        {**data,'entryRows':None}, {**data,'session':'premarket'},
                        {**data,'entryRows':rows+[row('MSFT')]},
                        {**data,'entryRows':[row('MP',quoteTimestamp=(NOW-timedelta(minutes=8)).isoformat()),row('AMD')]},
                        {**data,'updatedAt':(NOW-timedelta(minutes=7)).isoformat()}]:
            self.assertIsNone(market_entry_batch(invalid,configured_symbols={'AMD'},excluded_symbols={'MSFT'},enabled=True,now=NOW))
        self.assertEqual(admitted({**data,'entryCoverageVerified':False}),())
        self.assertEqual(admitted({**data,'entryRows':[]}),())
    def test_automatic_buy_requires_current_complete_batch(self):
        batch = (NOW.isoformat(), ('MP','AMD'))
        env = dict(v22_market_entry_enabled=lambda:True,v22_current_entry_batch=lambda:batch)
        isolated(MONOLITH,{'money_mode_buy'},env)
        self.assertIn('unavailable', env['money_mode_buy']([{'symbol':'AMD'}]))
        self.assertIn('incomplete', env['money_mode_buy']([{'symbol':'AMD'}],entry_batch=batch))
        self.assertIn('changed', env['money_mode_buy']([{'symbol':'AMD'}],entry_batch=('old',('AMD',))))
    def test_actual_order_boundary_rejects_changed_market_batch_even_for_core(self):
        broker=FakeBroker(); env=make_scope(broker)
        env['v22_current_entry_batch']=lambda:('new',('MP','AAPL'))
        with self.assertRaisesRegex(ValueError,'comparison changed'):
            env['market_buy_notional']('AAPL',50,scan=freeze_row('AAPL'),entry_batch=('old',('AAPL',)))
        self.assertEqual(broker.orders,[])
    def test_quote_gate(self):
        verify_discovery_quote({'bid':41.45,'ask':41.46,'timestamp':NOW.isoformat()},NOW)
        for q in [{'bid':41,'ask':42,'timestamp':NOW.isoformat()}, {'bid':41,'ask':41,'timestamp':(NOW-timedelta(minutes=3)).isoformat()}, {'bid':0,'ask':41,'timestamp':NOW.isoformat()}]:
            with self.assertRaises(ValueError): verify_discovery_quote(q,NOW)
    def test_verified_same_day_manual_fill_blocks(self):
        broker=FakeBroker();verify_no_daily_discovery_fill(broker,'MP',NOW)
        broker.fills=[{'id':'1','symbol':'MP','activity_type':'FILL','side':'sell','qty':'17.5','transaction_time':NOW.isoformat()}]
        with self.assertRaisesRegex(ValueError,'already traded today'):verify_no_daily_discovery_fill(broker,'MP',NOW)
        broker.fills=[{'malformed':'row'}]
        with self.assertRaisesRegex(ValueError,'unverified'):verify_no_daily_discovery_fill(broker,'MP',NOW)
    def test_actual_order_boundary_risk_cap_kept(self):
        broker=FakeBroker(); env=make_scope(broker)
        with patch.dict(os.environ,{'TRADEBOT_V20_RADAR_AUTO_ENTRY_ENABLED':'true'}):
            self.assertEqual(env['v20_entry_symbols'](),('MP',))
            self.assertTrue(env['two_stock_buy_allowed']('MP'))
            self.assertEqual(env['market_buy_notional']('MP',740,scan=freeze_row('MP')),3.73)
        self.assertEqual(len(broker.orders),1)
        self.assertEqual(broker.orders[0]['notional'],3.73)
        self.assertEqual(broker.orders[0]['client_order_id'],'tradebot-stock-simulation')
    def test_actual_order_boundary_rejects_unlisted_paused_untradeable_closed_and_history_failure(self):
        scenarios=[('unknown',lambda b,e:None,'LMT'),('pause',lambda b,e:e.update(TRADEBOT_STOCK_BUYS_PAUSED=True),'MP'),
            ('nonfractionable',lambda b,e:setattr(b,'fractionable',False),'MP'),('closed',lambda b,e:setattr(b,'open',False),'MP'),
            ('ETF',lambda b,e:setattr(b,'name','XYZ Leveraged ETF'),'MP'),('capacity',lambda b,e:e.update(ai_position_capacity_payload=lambda:{'availableSlots':0}),'MP'),
            ('unverified history',lambda b,e:setattr(b,'fills',None),'MP'),('manual sold',lambda b,e:setattr(b,'fills',[{'id':'1','symbol':'MP','activity_type':'FILL','side':'sell','qty':'17.5','transaction_time':datetime.now(UTC).isoformat()}]),'MP')]
        with patch.dict(os.environ,{'TRADEBOT_V20_RADAR_AUTO_ENTRY_ENABLED':'true'}):
            for label, mutate, symbol in scenarios:
                with self.subTest(label=label):
                    broker=FakeBroker();env=make_scope(broker);mutate(broker,env)
                    with self.assertRaises((ValueError,RuntimeError)):env['market_buy_notional'](symbol,740,scan=freeze_row(symbol))
                    self.assertEqual(broker.orders,[])
    def test_dynamic_removed_or_disabled_means_no_order(self):
        b=FakeBroker();env=make_scope(b)
        with patch.dict(os.environ,{'TRADEBOT_V20_RADAR_AUTO_ENTRY_ENABLED':'false'}):
            self.assertFalse(env['two_stock_buy_allowed']('MP'))
            self.assertTrue(env['two_stock_buy_allowed']('AAPL'))
            with self.assertRaises(ValueError):env['market_buy_notional']('MP',100,scan=freeze_row('MP'))
        self.assertEqual(b.orders,[])
    def test_new_symbol_uses_profit_only_exit_even_without_shortlist(self):
        b=FakeBroker();sell=Mock(return_value={'ok':True});positions=[
            {'symbol':'MP','price':102.31,'entry':100,'qty':.1,'highest':103,'pnlPct':2.31,'sellPreview':{'verifiedBotQuantity':.1}},
            {'symbol':'FANG','price':99,'entry':100,'qty':.1,'highest':100,'pnlPct':-1,'sellPreview':{'verifiedBotQuantity':.1}},
            {'symbol':'USAR','price':104,'entry':100,'qty':.1,'highest':104,'pnlPct':4,'sellPreview':{'verifiedBotQuantity':0}}]
        env=dict(trading_client=b,get_all_positions=lambda:positions,MANAGE_OUTSIDE_UNIVERSE_POSITIONS=False,
            current_universe=['AAPL'],has_open_order=lambda s:False,DUST_THRESHOLD=0,SMART_PORTFOLIO=NS(symbols=CORE),
            Decimal=Decimal,ROUND_TRIP_COST_ALLOWANCE=ROUND_TRIP_COST_ALLOWANCE,pdt_aware_should_avoid_sell=lambda *a:False,
            market_sell_qty=sell)
        isolated(MONOLITH,{'manage_money_mode_positions'},env)['manage_money_mode_positions']()
        sell.assert_called_once_with('MP',.1,entry=100.,price=102.31,reason='SMART PORTFOLIO PROFIT TARGET')

if __name__=='__main__':main()
