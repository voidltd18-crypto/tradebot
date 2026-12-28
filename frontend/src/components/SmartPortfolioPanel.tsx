import { useCallback, useEffect, useState } from "react";
import { Card } from "./Card";
import { gbp, usd } from "../lib/format";
import { API_URL, readJson } from "../lib/api";
import { POOL_STOCKS, POOL_MAX_WEIGHT_PCT, smartPortfolioPreview } from "../lib/smartPortfolio.mjs";
import type { AnyObj } from "../lib/types";

const COLORS = ["#38bdf8", "#a78bfa", "#fbbf24", "#34d399", "#fb7185"];

export function SmartPortfolioPanel({ data, plan, connected, authToken }: {
  data: AnyObj; plan: AnyObj; connected: boolean; authToken: string;
}) {
  const [weight, setWeight] = useState(2);
  const [equityCap, setEquityCap] = useState(0.5);
  const [selected, setSelected] = useState<string[]>([...POOL_STOCKS]);
  const [settings, setSettings] = useState<AnyObj>({});
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const sync = (json: AnyObj) => {
    setSettings(json);
    if (json.enabled === true) {
      setWeight(Number(json.weightPct));
      setEquityCap(Number(json.equityCapPct));
      setSelected(Array.isArray(json.symbols) ? json.symbols : []);
    }
  };
  const load = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/v19/smart-portfolio/settings`, {
        cache: "no-store", headers: { "X-Auth-Token": authToken, "x-api-key": authToken },
      });
      const json = await readJson(res);
      if (!res.ok) throw new Error("Live pool settings unavailable");
      sync(json); setError("");
    } catch (e: any) {
      setSettings({}); setError(e?.message || "Live settings unavailable");
    }
  }, [authToken]);
  useEffect(() => { load(); }, [load]);
  const enabled = settings.enabled === true;
  const adaptive = enabled && settings.adaptiveAllocation === true;
  const sliderMax = enabled ? Math.min(POOL_MAX_WEIGHT_PCT, Number(settings.maxWeightPct) || 2) : POOL_MAX_WEIGHT_PCT;
  const currentSymbols = Array.isArray(settings.symbols) ? settings.symbols : [];
  const dirty = enabled && ((adaptive && (equityCap !== Number(settings.equityCapPct) || settings.legacyCashLimit === true)) || weight !== Number(settings.weightPct)
    || selected.length !== currentSymbols.length || selected.some(s => !currentSymbols.includes(s)));
  const save = async () => {
    if (!enabled || !dirty || saving) return;
    const confirmation = adaptive
      ? `Set the maximum exposure per new real-money stock to ${equityCap}% of total account equity, including estimated costs? TradeBot will calculate smaller amounts automatically using qualified scanner evidence and protected cash. This replaces the old fixed cash target. Existing holdings will not be rebalanced. A profit-only exit does not limit downside.`
      : `Apply a ${weight}% free-cash target per new stock to real-money TradeBot execution? Actual orders remain within the ${settings.equityCapPct}% equity ceiling. Existing positions will not be rebalanced; this applies to future eligible orders only.`;
    if (!window.confirm(confirmation)) return;
    setSaving(true); setMessage(""); setError("");
    try {
      const res = await fetch(`${API_URL}/v19/smart-portfolio/settings`, {
        method: "POST", headers: { "Content-Type": "application/json", "X-Auth-Token": authToken, "x-api-key": authToken },
        body: JSON.stringify({ weightPct: weight, symbols: selected, ...(adaptive ? { equityCapPct: equityCap } : {}) }),
      });
      const json = await readJson(res);
      if (!res.ok) throw new Error(json?.detail || "Could not save live settings");
      sync(json); setMessage("Saved. Future qualifying orders use the updated allocation ceiling and live safeguards.");
    } catch (e: any) { setError(e?.message || "Save failed"); }
    finally { setSaving(false); }
  };
  const preview = smartPortfolioPreview({ data, plan, connected, weight, selected });
  const money = (n: number | null) => n === null ? "—" : preview.rate === null ? usd(n) : gbp(n * preview.rate);
  if (adaptive) {
    const now = Date.now();
    const fresh = (ts: any) => typeof ts === "string" && now - Date.parse(ts) >= 0 && now - Date.parse(ts) <= 120000;
    const verifiedPlan = preview.verified && plan.manual !== true && plan.adaptiveAllocation === true
      && plan.poolEquityCapPct === settings.equityCapPct && plan.legacyCashLimit === settings.legacyCashLimit
      && fresh(plan.createdAt) && plan.status === "READY" && preview.availableSlots !== null
      && preview.availableSlots > 0 && data.market?.isOpen === true;
    const allocations = verifiedPlan && Array.isArray(plan.allocations)
      ? plan.allocations.filter((row: AnyObj) => fresh(row.quoteTimestamp) && row.adaptiveSizing && Number.isFinite(row.notionalUsd) && row.notionalUsd > 0) : [];
    return <Card title="Smart Portfolio — Automatic Allocation" wide>
      <p className="notice">{settings.executionEnabled ? "Live automatic stock selection and sizing" : "Execution paused or unavailable"}</p>
      <div className="summary">
        <div><span>Saved maximum per new stock</span><b>{settings.equityCapPct}% of equity</b></div>
        <div><span>Protected-vault-excluded cash</span><b>{money(preview.availableUsd)}</b></div>
        <div><span>Stock positions / maximum</span><b>{preview.verified ? preview.existingStockCount : "—"} / 5</b></div>
        <div><span>Available new stock slots</span><b>{preview.availableSlots ?? "—"}</b></div>
      </div>
      <label style={{ display: "block", margin: "16px 0" }}>
        Maximum allocation for a new stock: <b>{equityCap}% of account equity</b>
        <input type="range" min={0.5} max={Number(settings.maxEquityCapPct) || 100} step={0.5}
          value={equityCap} disabled={saving} onChange={e => setEquityCap(Number(e.target.value))}
          style={{ display: "block", width: "100%" }} />
      </label>
      <p className="muted">Set once. TradeBot calculates actual allocations using absolute opportunity strength, confidence, observed volatility, drawdown, spread and available cash. It may buy less or nothing. Existing positions are not adjusted.</p>
      {settings.legacyCashLimit === true && <p className="notice">Your existing {settings.weightPct}% free-cash limit is also enforced until you explicitly apply a maximum above. Applying any maximum replaces that old cash limit.</p>}
      <div className="actions">
        <button disabled={!dirty || saving} onClick={save}>{saving ? "Saving..." : dirty ? "Apply maximum to live trading" : "Maximum saved"}</button>
        <button className="ghost" disabled={saving} onClick={load}>Refresh live settings</button>
      </div>
      {message && <p className="notice gain">{message}</p>}
      {error && <p className="notice loss">{error}</p>}
      {!preview.verified && <p className="notice loss">{preview.cashReason}. No funded estimate shown.</p>}
      <h3>Current qualified allocation</h3>
      {allocations.length ? <div className="table-wrap"><table>
        <thead><tr><th>Stock</th><th>Planned buy</th><th>Strength</th><th>Risk adjustment</th><th>Volatility</th><th>Drawdown</th></tr></thead>
        <tbody>{allocations.map((row: AnyObj) => <tr key={row.symbol}>
          <td><b>{row.symbol}</b></td><td>{money(row.notionalUsd)}</td>
          <td>{(100 * row.adaptiveSizing.strength).toFixed(1)}%</td>
          <td>{(100 * row.adaptiveSizing.riskFactor).toFixed(1)}%</td>
          <td>{row.adaptiveSizing.observedVolatilityPct.toFixed(3)}%</td>
          <td>{row.adaptiveSizing.observedDrawdownPct.toFixed(2)}%</td>
        </tr>)}</tbody>
      </table></div> : <p className="muted">No current verified allocation. TradeBot can retain cash when opportunities or capacity are unavailable.</p>}
      <p className="muted">One new order per cycle, up to five stocks including manual holdings. A plan is not a broker fill. Profit-only exits target {settings.profitTargetPct}% after estimated costs and can leave losing positions open.</p>
    </Card>;
  }
  const cash = preview.availableUsd ?? 0;
  let angle = 0;
  const slices = preview.rows.filter(row => row.targetUsd > 0).map(row => {
    const start = angle;
    angle += cash > 0 ? 360 * row.targetUsd / cash : 0;
    return `${COLORS[POOL_STOCKS.indexOf(row.symbol)]} ${start}deg ${angle}deg`;
  });
  const donut = `conic-gradient(${[...slices, `#334155 ${Math.min(angle, 360)}deg 360deg`].join(", ")})`;
  return <Card title="Smart Portfolio" wide>
    <p className="notice">{enabled
      ? settings.executionEnabled ? "LIVE POOL — real-money entry rules active. Only eligible stocks can be bought." : "Pool configured — bot execution is paused or unavailable."
      : "Read-only preview — does not place orders or modify holdings."}</p>
    {enabled && <p className="muted">Saved live weight: {settings.weightPct}% · equity maximum: {settings.equityCapPct}% · profit exit floor: {settings.profitTargetPct}% after estimated costs. Select stocks and apply changes to update future orders only.</p>}
    <div className="actions" role="group" aria-label="Stocks in the proposed pool">
      {POOL_STOCKS.map((symbol, index) => <label key={symbol} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
        <input type="checkbox" checked={selected.includes(symbol)} disabled={saving}
          onChange={e => setSelected(previous => e.target.checked ? [...previous, symbol] : previous.filter(s => s !== symbol))} />
        <span style={{ color: COLORS[index] }}>{symbol}</span>
      </label>)}
    </div>
    <label style={{ display: "block", margin: "16px 0" }}>
      Target share of free cash per selected stock: <b>{weight}%</b>
      <input type="range" min={0.5} max={sliderMax} step={0.5} value={weight} disabled={saving}
        onChange={e => setWeight(Number(e.target.value))} style={{ display: "block", width: "100%" }} />
    </label>
    {enabled && <p className="muted">This slider changes the cash target, not the {settings.equityCapPct}% account-equity order ceiling. Actual orders may be much smaller. The scenario never allocates more than the available cash.</p>}
    <div className="actions">
      {enabled && <button disabled={!dirty || saving} onClick={save}>{saving ? "Saving..." : dirty ? "Apply live allocation" : "Allocation saved"}</button>}
      <button className="ghost" disabled={saving} onClick={load}>Refresh live settings</button>
    </div>
    {enabled && !dirty && !message && <p className="muted">Current settings are already saved. Move the slider or change selected stocks to enable Apply.</p>}
    {message && <p className="notice gain">{message}</p>}
    {error && <p className="notice loss">{error}</p>}
    {!preview.verified && <p className="notice loss">{preview.cashReason}. No funded estimate shown.</p>}
    {preview.verified && preview.independent && <p className="muted">Broker cash updated {new Date(preview.snapshotAt).toLocaleTimeString()} · refreshed independently of the trading scanner.</p>}
    <div style={{ display: "flex", flexWrap: "wrap", gap: 22, alignItems: "center", marginBottom: 18 }}>
      <div role="img" aria-label={preview.verified ? `Scenario allocates ${cash ? (100 * preview.targetUsd / cash).toFixed(1) : "0"} percent of free cash` : "Allocation unavailable"}
        style={{ width: 164, height: 164, flexShrink: 0, borderRadius: "50%", background: donut, display: "grid", placeItems: "center" }}>
        <div style={{ width: 118, height: 118, borderRadius: "50%", background: "#0f172a", display: "grid", placeContent: "center", textAlign: "center" }}>
          <strong>{preview.verified ? money(preview.targetUsd) : "—"}</strong>
          <small>Target pool</small>
        </div>
      </div>
      <div className="summary" style={{ flex: "1 1 230px" }}>
        <div><span>Free cash (vault excluded)</span><b>{money(preview.availableUsd)}</b></div>
        <div><span>Scenario reserve</span><b>{money(preview.reserveUsd)}</b></div>
        <div><span>Stock positions / maximum</span><b>{preview.verified ? preview.existingStockCount : "—"} / 5</b></div>
        <div><span>New pool stock slots</span><b>{preview.verified ? preview.scenarioSlots : "—"}</b></div>
        <div><span>Illustrative profit at +2% net</span><b>{money(preview.verified ? preview.hypotheticalProfitUsd : null)}</b></div>
        <div><span>Current live stock limit / available slots</span><b>{preview.liveLimit ?? "—"} / {preview.availableSlots ?? "—"}</b></div>
      </div>
    </div>
    <div className="table-wrap"><table>
      <thead><tr><th>Stock</th><th>Scenario target</th><th>Existing live plan</th><th>Latest gate status</th></tr></thead>
      <tbody>{preview.rows.map(row => <tr key={row.symbol}>
        <td><b style={{ color: COLORS[POOL_STOCKS.indexOf(row.symbol)] }}>{row.symbol}</b></td>
        <td>{row.waiting ? "Waitlist (scenario)" : money(preview.verified ? row.targetUsd : null)}</td>
        <td>{money(row.livePlanUsd)}</td><td>{row.status}</td>
      </tr>)}
      {!preview.rows.length && <tr><td colSpan={4}>No pool stocks selected.</td></tr>}</tbody>
    </table></div>
    <p className="muted">The chart shows targets from the current cash snapshot in display order, capped by the remaining scenario cash; it is not a stock ranking or the actual order size. The live scanner independently chooses qualifying entries, one new order per cycle, after ownership, cash, account, quote and equity-cap checks. A 2% net outcome is not guaranteed; losing positions can remain occupied.</p>
  </Card>;
}
