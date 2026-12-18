import test from "node:test";
import assert from "node:assert/strict";
import { smartPortfolioPreview, POOL_STOCKS } from "../src/lib/smartPortfolio.mjs";

const now = Date.parse("2026-12-18T15:00:00Z");
const timestamp = new Date(now).toISOString();
const data = {
  statusCacheReady: true, accountSnapshotUpdatedAt: timestamp,
  account: { cash: 740.28, buyingPower: 900 }, fx: { usdToGbp: 0.78 },
  banking: { profitVault: { workingCapitalUsd: 740.28 } },
  positions: [{ symbol: "MARA" }], market: { isOpen: true },
  approvedStockSymbols: POOL_STOCKS,
  positionCapacity: { stockPositionLimit: 1, availableSlots: 0 },
};
const preview = (overrides = {}) => smartPortfolioPreview({ data, connected: true, now, ...overrides });

test("four new 2% slices because MARA counts toward the five-stock cap", () => {
  const p = preview();
  assert.equal(p.rows.length, 5);
  assert.equal(p.rows[0].targetUsd, 14.8);
  assert.equal(p.targetUsd, 59.2);
  assert.equal(p.reserveUsd, 681.08);
  assert.equal(p.scenarioSlots, 4);
  assert.equal(p.rows.filter(r => r.waiting).length, 1);
  assert.equal(p.liveLimit, 1);
  assert.equal(p.availableSlots, 0);
  assert.ok(p.rows.every(r => r.livePlanUsd === null));
});

test("cash never exceeds broker cash, buying power or vault; zero is valid", () => {
  const limited = { ...data, banking: { profitVault: { workingCapitalUsd: 0 } } };
  assert.equal(preview({ data: limited }).availableUsd, 0);
  assert.equal(preview({ data: limited }).targetUsd, 0);
  const noVault = { ...data, banking: {} };
  assert.equal(preview({ data: noVault }).availableUsd, null);
  const noMargin = { ...data, account: { cash: 30, buyingPower: 900 } };
  assert.equal(preview({ data: noMargin }).availableUsd, 30);
});

test("negative, stale, malformed or disconnected snapshots have no funded scenario", () => {
  for (const d of [
    { ...data, accountSnapshotUpdatedAt: new Date(now - 301000).toISOString(), quickStatusUpdatedAt: timestamp },
    { ...data, accountSnapshotUpdatedAt: null, quickStatusUpdatedAt: timestamp },
    { ...data, account: { cash: -1, buyingPower: 900 } },
    { ...data, positions: undefined },
    { ...data, positions: {} },
    { ...data, statusCacheReady: false },
  ]) assert.equal(preview({ data: d }).availableUsd, null);
  assert.equal(preview({ connected: false }).availableUsd, null);
});

test("already held symbols excluded, checkboxes deduplicate, target bounded", () => {
  const p = preview({ data: { ...data, positions: [{ symbol: "META" }] },
    selected: ["META", "AMD", "AMD", "MARA"], weight: 100 });
  assert.deepEqual(p.rows.map(r => r.symbol), ["META", "AMD"]);
  assert.equal(p.rows[0].existing, true);
  assert.equal(p.rows[0].targetUsd, 0);
  assert.equal(p.weightPct, 100);
  assert.equal(p.targetUsd, 740.28);
});

test("only a fresh existing live plan is displayed, never synthesized", () => {
  const plan = { status: "READY", createdAt: timestamp, allocations: [
    { symbol: "AMD", notionalUsd: 3.69, quoteTimestamp: timestamp },
  ], entryGateAudit: { decisions: [{ symbol: "META", quoteTimestamp: timestamp, reason: "weak momentum" }] } };
  const freeSlotData = { ...data, positions: [], positionCapacity: { stockPositionLimit: 1, availableSlots: 1 } };
  const result = preview({ plan, data: freeSlotData });
  assert.ok(preview({ plan }).rows.every(r => r.livePlanUsd === null));
  // The plan is reported as a snapshot, not authorization; stale/closed/manual plans suppress it.
  assert.equal(result.rows.find(r => r.symbol === "AMD").livePlanUsd, 3.69);
  assert.equal(result.rows.find(r => r.symbol === "META").status, "weak momentum");
  for (const p of [{ ...plan, manual: true }, { ...plan, status: "STALE_PREVIEW" },
                   { ...plan, createdAt: new Date(now - 301000).toISOString() },
                   { ...plan, allocations: [{ ...plan.allocations[0], quoteTimestamp: new Date(now - 301000).toISOString() }] }]) {
    assert.ok(preview({ plan: p, data: freeSlotData }).rows.every(r => r.livePlanUsd === null));
  }
  assert.ok(preview({ plan, data: { ...freeSlotData, market: { isOpen: false } } }).rows.every(r => r.livePlanUsd === null));
  assert.ok(preview({ plan, data: { ...freeSlotData, approvedStockSymbols: ["META"] } }).rows.every(r => r.livePlanUsd === null));
});

test("broker stock count includes other holdings, and crypto does not take a stock slot", () => {
  const p = preview({ data: { ...data, positions: [{ symbol: "MARA" }, { symbol: "XRPUSD", assetClass: "crypto" }],
    positionCapacity: { openStockPositions: 3, stockPositionLimit: 5, availableSlots: 2 } } });
  assert.equal(p.existingStockCount, 3);
  assert.equal(p.scenarioSlots, 2);
  assert.equal(p.rows.filter(r => !r.waiting).length, 2);
});
test("no new scenario allocation when five stocks already held", () => {
  const p = preview({ data: { ...data, positions: ["MARA", "AAPL", "MSFT", "TSLA", "AVGO"].map(symbol => ({ symbol })) } });
  assert.equal(p.scenarioSlots, 0);
  assert.equal(p.targetUsd, 0);
});


test("100% target is bounded by all available cash across multiple selected stocks", () => {
  for (const weight of [50, 75, 100, 1000]) {
    const p = preview({ weight });
    assert.equal(p.targetUsd, 740.28);
    assert.equal(p.reserveUsd, 0);
    assert.ok(p.rows.every(row => row.targetUsd >= 0));
  }
  const p = preview({ weight: 100 });
  assert.equal(p.rows.filter(row => row.targetUsd > 0).length, 1);
  assert.equal(p.weightPct, 100);
});


test("freshness is tied to the actual account snapshot, not a manual UI touch", () => {
  assert.equal(preview({ data: { ...data, quickStatusUpdatedAt: undefined } }).verified, true);
  assert.equal(preview({ data: { ...data, accountSnapshotUpdatedAt: null, quickStatus: true, quickStatusUpdatedAt: timestamp } }).verified, true);
  assert.equal(preview({ data: { ...data, accountSnapshotUpdatedAt: null, quickStatusUpdatedAt: timestamp } }).verified, false);
});


test("independent broker cash stays usable even when the trading loop snapshot is stale", () => {
  const independent = {ok:true, checkedAt:timestamp, availableUsd:702.17, usdToGbp:0.78, positions:[{symbol:"MARA", assetClass:"us_equity"}], openStockPositions:1, stockLimit:5, availableSlots:4};
  const p = preview({data:{...data, statusCacheReady:false, accountSnapshotUpdatedAt:new Date(now-1800000).toISOString(), positions:[], smartPortfolioCashSnapshot:independent}});
  assert.equal(p.verified,true); assert.equal(p.availableUsd,702.17); assert.equal(p.existingStockCount,1); assert.equal(p.availableSlots,4); assert.equal(p.targetUsd,56.16);
  for (const snapshot of [null, {...independent, ok:false}, {...independent, checkedAt:new Date(now-301000).toISOString()}, {...independent, availableUsd:-1}, {...independent, positions:null}]) {
    const bad = preview({data:{...data, smartPortfolioCashSnapshot:snapshot}});
    assert.equal(bad.verified,false); assert.equal(bad.availableUsd,null);
  }
});
