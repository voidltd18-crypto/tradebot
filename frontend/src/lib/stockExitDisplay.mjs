// Presentation helpers: only backend-supplied targets are authoritative.
// Unknown data is never formatted as $0 or mistaken for a live signal.
export const finiteValue = (value) => typeof value === "number" && Number.isFinite(value) ? value : null;
export const positiveValue = (value) => finiteValue(value) !== null && value > 0 ? value : null;

export function stockExitView(position) {
  const e = position?.exitDisplay;
  if (position?.assetClass !== "us_equity" || !["PROFIT_ONLY","PROFIT_OR_HEALTH_EXIT"].includes(e?.policy)) return null;
  const target = positiveValue(e.targetPrice);
  return {...e, targetPrice:target,
    currentBid:positiveValue(e.currentBid),
    estimatedNetPnl:finiteValue(e.estimatedNetPnl),
    estimatedNetPnlPct:finiteValue(e.estimatedNetPnlPct),
    estimatedNetPnlAtTarget:finiteValue(e.estimatedNetPnlAtTarget),
    progressPct:finiteValue(e.progressPct) === null ? null : Math.max(0,Math.min(100,e.progressPct)),
    priceRemaining:finiteValue(e.priceRemaining) !== null && e.priceRemaining >= 0 ? e.priceRemaining : null,
    percentRemaining:finiteValue(e.percentRemaining) !== null && e.percentRemaining >= 0 ? e.percentRemaining : null,
    state:typeof e.state === "string" ? e.state : "EXIT DATA UNAVAILABLE",
    reason:typeof e.reason === "string" ? e.reason : "Waiting for live exit details."};
}

export function matchingReplayBasis(position, session) {
  const entry = positiveValue(position?.entry), recorded = positiveValue(session?.entryPrice);
  if (entry === null || recorded === null) return false;
  return Math.abs(entry-recorded) <= Math.max(.01,entry*.0005);
}
