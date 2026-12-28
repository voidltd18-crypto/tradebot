import {test} from 'node:test';
import assert from 'node:assert/strict';
import {livePortfolioView,PORTFOLIO_MAX_AGE_MS} from '../src/lib/livePortfolio.mjs';

const now=Date.now();
const snapshot={ok:true,checkedAt:new Date(now-2000).toISOString(),
    account:{equity:752.8,cash:726.19,buyingPower:726.19,pnlDay:-.05},
    availableUsd:724.19,usdToGbp:.7824,vaultReserveUsd:0,cashBufferUsd:2,tradingCapitalUsd:752.8,
    positions:[{symbol:'TSLA',assetClass:'us_equity'}],positionDetails:[{symbol:'TSLA',assetClass:'us_equity',qty:.25,marketValue:26.61,pnl:0,pnlPct:0}],
    openStockPositions:1,stockLimit:5,availableSlots:4};
const data={account:{equity:800,cash:800,buyingPower:800},positions:[],maxPositions:6,banking:{profitVault:{workingCapitalGbp:700}},smartPortfolioCashSnapshot:snapshot};
const view=(overrides={},time=now,connected=true)=>livePortfolioView({...data,smartPortfolioCashSnapshot:{...snapshot,...overrides}},time,connected);
test('fresh broker data wins over stale historical cache and legacy banking',()=>{
  const v=view();assert.equal(v.equityUsd,752.8);assert.equal(v.freeCashUsd,724.19);assert.equal(v.cashUsd,726.19);
  assert.equal(v.stockCount,1);assert.equal(v.stockLimit,5);assert.equal(v.positions[0].symbol,'TSLA');assert.ok(v.positionsVerified);
});
test('zero cash and zero positions are real verified values',()=>{
  const v=view({availableUsd:0,account:{...snapshot.account,cash:0},positions:[],positionDetails:[],openStockPositions:0});
  assert.equal(v.freeCashUsd,0);assert.equal(v.stockCount,0);assert.ok(v.positionsVerified);assert.ok(v.accountVerified);
});
test('stale disconnected or failed snapshots show unknown, not stale or false zero',()=>{
  for(const v of [view({},now+PORTFOLIO_MAX_AGE_MS),view({},now,false),view({ok:false}),livePortfolioView({...data,smartPortfolioCashSnapshot:null},now)]){
    assert.equal(v.freeCashUsd,null);assert.equal(v.stockCount,null);assert.equal(v.equityUsd,null);assert.equal(v.positionsVerified,false);
  }
});
test('invalid cash and mismatched positions never appear verified',()=>{
  assert.equal(view({availableUsd:999}).freeCashUsd,null);
  assert.equal(view({positionDetails:[]}).positionsVerified,false);
  assert.equal(view({openStockPositions:0}).stockCount,null);
});
test('absent FX preserves USD facts rather than replacing with a guessed rate',()=>{
  const v=view({usdToGbp:null});assert.equal(v.rate,null);assert.equal(v.freeCashUsd,724.19);
});
test('backward compatible while backend restarts: verified cash and count, no fictitious detail',()=>{
  const v=view({account:undefined,positionDetails:undefined});
  assert.equal(v.freeCashUsd,724.19);assert.equal(v.stockCount,1);assert.equal(v.equityUsd,null);assert.equal(v.positionsVerified,false);
});
