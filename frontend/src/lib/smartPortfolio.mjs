// Smart Portfolio is a dashboard-only scenario calculator. It cannot submit orders.
// USD cents are used for allocation arithmetic; GBP is display-only.
export const POOL_STOCKS = ["META", "AMZN", "GOOGL", "NVDA", "AMD"];
export const POOL_STOCK_LIMIT = 5;
export const POOL_MAX_WEIGHT_PCT = 100;
const MAX_AGE_MS = 5 * 60 * 1000;

function number(value) {
  if (value == null || value === "" || typeof value === "boolean") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}
function fresh(timestamp, now) {
  const parsed = typeof timestamp === "string" ? Date.parse(timestamp) : NaN;
  return Number.isFinite(parsed) && now - parsed >= 0 && now - parsed <= MAX_AGE_MS;
}
const symbolOf = row => String(row?.symbol ?? "").trim().toUpperCase();
const array = value => Array.isArray(value) ? value : [];

export function smartPortfolioPreview({
  data = {}, plan = {}, selected = POOL_STOCKS, weight = 2,
  connected = false, now = Date.now(),
} = {}) {
  // A zero vault balance is meaningful. Never fall back to buying power alone.
  const account = data.account ?? {};
  const vault = data.banking?.profitVault ?? {};
  const independent = Object.prototype.hasOwnProperty.call(data, "smartPortfolioCashSnapshot");
  const snapshot = data.smartPortfolioCashSnapshot ?? {};
  const figures = (independent ? [snapshot.availableUsd] : [account.cash, account.buyingPower, vault.workingCapitalUsd]).map(number);
  const cashGbp = number(account.cashGbp);
  const cashUsd = number(account.cash);
  const rate = independent ? number(snapshot.usdToGbp) : number(data.fx?.usdToGbp) ?? (cashGbp !== null && cashUsd > 0 ? cashGbp / cashUsd : null);
  const snapshotAt = independent ? snapshot.checkedAt : data.accountSnapshotUpdatedAt ?? (data.quickStatus === true ? data.quickStatusUpdatedAt : null);
  const positions = independent ? snapshot.positions : data.positions;
  const capacity = independent ? {openStockPositions: snapshot.openStockPositions, stockPositionLimit: snapshot.stockLimit, availableSlots: snapshot.availableSlots} : data.positionCapacity;
  const verified = connected && (independent ? snapshot.ok === true : data.statusCacheReady === true)
    && fresh(snapshotAt, now) && figures.every(n => n !== null && n >= 0) && Array.isArray(positions)
    && (!independent || (Number.isInteger(snapshot.openStockPositions) && snapshot.openStockPositions >= 0 && snapshot.stockLimit === POOL_STOCK_LIMIT));
  const cashReason = !connected ? "Dashboard disconnected" : independent && snapshot.ok !== true ? (snapshot.reason || "Refreshing broker cash") : !fresh(snapshotAt, now) ? "Account snapshot is stale" : "Account or protected cash could not be verified";
  const cashCents = verified ? Math.floor(Math.min(...figures) * 100 + 1e-7) : null;
  const weightPct = Math.min(POOL_MAX_WEIGHT_PCT, Math.max(0.5, number(weight) ?? 2));
  const symbols = POOL_STOCKS.filter(s => array(selected).includes(s));
  const held = new Set(array(positions).map(symbolOf));
  // The preview cannot assume a holding is crypto unless explicitly identified.
  const stockSymbols = new Set(array(positions).filter(p => !String(p?.assetClass ?? "").toLowerCase().includes("crypto")).map(symbolOf).filter(Boolean));
  const brokerStockCount = number(capacity?.openStockPositions);
  const existingStockCount = Math.max(stockSymbols.size, brokerStockCount ?? 0);
  const scenarioSlots = Math.max(0, POOL_STOCK_LIMIT - existingStockCount);
  let remainingSlots = scenarioSlots;
  let remainingCashCents = cashCents ?? 0;
  const approved = Array.isArray(data.approvedStockSymbols) ? new Set(data.approvedStockSymbols) : null;
  const planFresh = verified && plan.manual !== true && fresh(plan.createdAt, now)
    && !["STALE_PREVIEW", "PREVIEW_UNAVAILABLE"].includes(plan.status);
  const currentMarket = data.market?.isOpen === true;
  const audit = array(plan.entryGateAudit?.decisions);
  const decisions = array(plan.decisions);
  const allocations = array(plan.allocations);
  // Display the existing plan, never construct a new live allocation from raw scans.
  const rows = symbols.map(symbol => {
    const existing = held.has(symbol);
    const waiting = !existing && remainingSlots <= 0;
    if (!existing && !waiting) remainingSlots -= 1;
    const targetCents = verified && !existing && !waiting
      ? Math.min(remainingCashCents, Math.floor(cashCents * weightPct / 100 + 1e-7)) : 0;
    remainingCashCents -= targetCents;
    const gate = audit.find(row => symbolOf(row) === symbol);
    const decision = decisions.find(row => symbolOf(row) === symbol);
    const allocation = allocations.find(row => symbolOf(row) === symbol);
    const quoteFresh = fresh(gate?.quoteTimestamp ?? allocation?.quoteTimestamp, now);
    const amount = number(allocation?.notionalUsd);
    const hasLivePlan = !existing && planFresh && currentMarket && quoteFresh
      && plan.status === "READY" && number(capacity?.availableSlots) > 0
      && fresh(allocation?.quoteTimestamp, now)
      && amount !== null && amount > 0 && (!approved || approved.has(symbol));
    let status = "Waiting for current broker and scanner data";
    if (existing) status = "Already held — excluded from new pool funding";
    else if (approved && !approved.has(symbol)) status = "Outside current approved stock list";
    else if (!verified) status = "Account snapshot unavailable";
    else if (!currentMarket) status = "Market closed or unverified";
    else if (planFresh && quoteFresh) {
      if (hasLivePlan) status = "In existing live plan (not an order)";
      else status = String(decision?.reason ?? gate?.reason ?? "No current live allocation");
    }
    return { symbol, existing, waiting, targetUsd: targetCents / 100,
      livePlanUsd: hasLivePlan ? amount : null, status };
  });
  const totalCents = rows.reduce((sum, row) => sum + Math.round(row.targetUsd * 100), 0);
  return {
    verified, cashReason, snapshotAt, independent, weightPct, rows, existingStockCount, scenarioSlots, rate: rate !== null && rate > 0 ? rate : null,
    availableUsd: cashCents === null ? null : cashCents / 100,
    targetUsd: totalCents / 100,
    reserveUsd: cashCents === null ? null : Math.max(0, cashCents - totalCents) / 100,
    // A scenario target, not the current automatic exit rule and not a return forecast.
    hypotheticalProfitUsd: totalCents / 100 * 0.02,
    liveLimit: number(capacity?.stockPositionLimit),
    availableSlots: verified ? number(capacity?.availableSlots) : null,
  };
}
