import {test} from 'node:test';
import assert from 'node:assert/strict';
import {stockExitView,matchingReplayBasis,finiteValue} from '../src/lib/stockExitDisplay.mjs';
const position={assetClass:'us_equity',entry:289.026,exitDisplay:{policy:'PROFIT_ONLY',targetPrice:295.68,currentBid:289.70,estimatedNetPnl:-.03,progressPct:10.4,state:'HOLD — TARGET NOT REACHED'}};
test('only authenticated backend profit-only levels, no trail fallback',()=>{
 assert.equal(stockExitView(position).targetPrice,295.68);
 assert.equal(stockExitView({...position,exitDisplay:undefined,trailStartPrice:291.92}),null);
 assert.equal(stockExitView({...position,assetClass:'crypto'}),null);
});
test('missing does not become zero; real zero and negative profit are retained',()=>{
 const v=stockExitView(position);assert.equal(v.estimatedNetPnl,-.03);assert.equal(v.priceRemaining,null);
 assert.equal(finiteValue(0),0);assert.equal(finiteValue(null),null);assert.equal(finiteValue(''),null);
 assert.equal(stockExitView({...position,exitDisplay:{...position.exitDisplay,progressPct:105}}).progressPct,100);
});
test('recorded price history must match live cost basis',()=>{
 assert.equal(matchingReplayBasis(position,{entryPrice:289.026}),true);
 assert.equal(matchingReplayBasis(position,{entryPrice:288}),false);
 assert.equal(matchingReplayBasis(position,{}),false);
});
test('explicit active health policy preserves authoritative profit target and health diagnostics',()=>{
 const v=stockExitView({...position,exitDisplay:{...position.exitDisplay,policy:"PROFIT_OR_HEALTH_EXIT",health:{state:"WEAKENING"}}});
 assert.equal(v.targetPrice,295.68);assert.equal(v.health.state,"WEAKENING");
});
