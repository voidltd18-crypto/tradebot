// Display-only personal account equity goal. Never provides a trading signal.
export const RECOVERY_GOAL_STORAGE_KEY = "tradebot.recoveryGoalGbp.v1";

export function parseRecoveryGoal(value) {
  if (typeof value !== "number" && typeof value !== "string") return null;
  const raw = String(value).trim();
  if (!/^\d{1,9}(?:\.\d{1,2})?$/.test(raw)) return null;
  const n = Number(raw);
  return Number.isFinite(n) && n > 0 ? n : null;
}

export function recoveryGoalFromHash(hash) {
  const match = /^#recovery-target=([^&]*)$/.exec(hash || "");
  if (!match) return null;
  try { return parseRecoveryGoal(decodeURIComponent(match[1])); } catch { return null; }
}

export function recoveryProgress(portfolio, targetValue) {
  const target = parseRecoveryGoal(targetValue);
  const unknown = {target, equity:null, remaining:null, exceeded:null, percent:null, barPercent:null, growthRequired:null, reached:false};
  if (!target || portfolio?.active !== true || portfolio?.accountVerified !== true
    || typeof portfolio.equityUsd !== "number" || !Number.isFinite(portfolio.equityUsd) || portfolio.equityUsd < 0
    || typeof portfolio.rate !== "number" || !Number.isFinite(portfolio.rate) || portfolio.rate <= 0) return unknown;
  const equity = Math.round(portfolio.equityUsd * portfolio.rate * 100) / 100;
  if (!Number.isFinite(equity)) return unknown;
  const percent = 100 * equity / target;
  return {target,equity,remaining:Math.max(0,Math.round((target-equity)*100)/100),
    exceeded:Math.max(0,Math.round((equity-target)*100)/100),percent,
    barPercent:Math.min(100,Math.max(0,percent)),
    growthRequired:equity > 0 ? Math.max(0,(target/equity-1)*100) : null,reached:equity >= target};
}
