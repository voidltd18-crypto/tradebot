import {test} from "node:test";
import assert from "node:assert/strict";
import {parseRecoveryGoal,recoveryGoalFromHash,recoveryProgress} from "../src/lib/recoveryGoal.mjs";
const view={active:true,accountVerified:true,equityUsd:800,rate:.75};
test("verified converted GBP equity drives progress, gap and required growth",()=>{
  const p=recoveryProgress(view,1000);
  assert.equal(p.equity,600);assert.equal(p.remaining,400);assert.equal(p.percent,60);
  assert.equal(p.barPercent,60);assert.ok(Math.abs(p.growthRequired-66.6666666667)<1e-8);
});
test("missing or unverified FX/equity never shows a bogus zero",()=>{
  for(const v of [null,{...view,active:false},{...view,accountVerified:false},{...view,rate:null},{...view,rate:0},{...view,equityUsd:null},{...view,equityUsd:NaN}]){
    const p=recoveryProgress(v,1000);assert.equal(p.equity,null);assert.equal(p.percent,null);assert.equal(p.remaining,null);
  }
});
test("reached or exceeded targets are accurate; progress bar clamps",()=>{
  const p=recoveryProgress({...view,equityUsd:1600},1000);
  assert.equal(p.equity,1200);assert.equal(p.remaining,0);assert.equal(p.exceeded,200);assert.equal(p.percent,120);assert.equal(p.barPercent,100);assert.equal(p.reached,true);assert.equal(p.growthRequired,0);
});
test("verified zero equity is zero but required growth is undefined",()=>{
  const p=recoveryProgress({...view,equityUsd:0},1000);
  assert.equal(p.equity,0);assert.equal(p.remaining,1000);assert.equal(p.percent,0);assert.equal(p.growthRequired,null);
});
test("target and one-click setup fragment are strictly validated",()=>{
  assert.equal(parseRecoveryGoal("1000.50"),1000.5);assert.equal(recoveryGoalFromHash("#recovery-target=1000.50"),1000.5);
  for(const n of [null,"",0,-1,"1e3","1.001",NaN,Infinity,true,{}]) assert.equal(parseRecoveryGoal(n),null);
  for(const h of ["#other=1000","#recovery-target=0","#recovery-target=1000&x=y","#recovery-target=%FF"]) assert.equal(recoveryGoalFromHash(h),null);
});
