// Read-only dashboard projection: one broker snapshot, never mixed with older
// research/status or the legacy banking balance. Stale data is unknown, not zero.
export const PORTFOLIO_MAX_AGE_MS = 75000;
const finite = (x) => x !== null && x !== undefined && x !== "" && typeof x !== "boolean" && Number.isFinite(Number(x)) ? Number(x) : null;
const nonnegative = (x) => { const v = finite(x); return v !== null && v >= 0 ? v : null; };

export function livePortfolioView(data, now=Date.now(), connected=true) {
  const active = Object.prototype.hasOwnProperty.call(data ?? {}, "smartPortfolioCashSnapshot");
  if (!active) return {active:false};
  const s = data.smartPortfolioCashSnapshot;
  const timestamp = typeof s?.checkedAt === "string" ? Date.parse(s.checkedAt) : NaN;
  const ageMs = now - timestamp;
  const fresh = connected && s?.ok === true && Number.isFinite(ageMs) && ageMs >= 0 && ageMs <= PORTFOLIO_MAX_AGE_MS;
  const base = {active:true, checkedAt: s?.checkedAt ?? null, ageMs,
    reason: !connected ? "Dashboard disconnected" : s?.ok !== true ? (s?.reason || "Awaiting broker snapshot") : !fresh ? "Broker snapshot is stale" : "Awaiting verified account details",
    accountVerified:false, positionsVerified:false, positions:[], stockCount:null, stockLimit:null,
    freeCashUsd:null, cashUsd:null, equityUsd:null, buyingPowerUsd:null, vaultReserveUsd:null, tradingCapitalUsd:null, pnlDayUsd:null, rate:null};
  if (!fresh) return base;
  const stockCount = nonnegative(s.openStockPositions);
  const limit = nonnegative(s.stockLimit);
  const available = nonnegative(s.availableUsd);
  const cash = nonnegative(s.account?.cash);
  const buyingPower = nonnegative(s.account?.buyingPower);
  const equity = nonnegative(s.account?.equity);
  const reserve = nonnegative(s.vaultReserveUsd);
  const capital = nonnegative(s.tradingCapitalUsd);
  const rate = finite(s.usdToGbp);
  const inventory = Array.isArray(s.positions) ? s.positions : null;
  const details = Array.isArray(s.positionDetails) ? s.positionDetails : null;
  const unique = (rows) => rows && rows.every(p=>typeof p?.symbol === "string" && p.symbol.length>0 && ["us_equity","crypto"].includes(p.assetClass)) && new Set(rows.map(p=>p.symbol)).size===rows.length;
  const stockCountValid = Number.isInteger(stockCount) && stockCount>=0 && Number.isInteger(limit) && limit>0 && unique(inventory) && inventory.filter(p=>p.assetClass==="us_equity").length===stockCount;
  const positionDetailsValid = stockCountValid && unique(details) && details.length===inventory.length
    && details.every(p=>finite(p.qty)>0 && inventory.some(i=>i.symbol===p.symbol&&i.assetClass===p.assetClass));
  // Older backend deployments can still report verified free cash and count;
  // never fall back to legacy mixed-time account figures during rollout.
  const balancesValid = [cash,buyingPower,equity,available].every(v=>v!==null) && available <= Math.min(cash,buyingPower,equity)+0.011;
  return {...base, reason: balancesValid ? (positionDetailsValid ? "Broker snapshot verified" : "Broker account verified; holdings detail unavailable") : base.reason, accountVerified:balancesValid,
    positionsVerified:!!positionDetailsValid, positions: positionDetailsValid ? details.map(p=>({...p,liveBrokerSnapshot:true})) : [],
    stockCount: stockCountValid ? stockCount : null, stockLimit:stockCountValid ? limit : null,
    freeCashUsd:balancesValid || s.account == null ? available : null, cashUsd:balancesValid?cash:null, equityUsd:balancesValid?equity:null,
    buyingPowerUsd:balancesValid?buyingPower:null, vaultReserveUsd:balancesValid?reserve:null,
    tradingCapitalUsd:balancesValid?capital:null, pnlDayUsd:balancesValid?finite(s.account?.pnlDay):null,
    rate:rate!==null&&rate>0?rate:null};
}
