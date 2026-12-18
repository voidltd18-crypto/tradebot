import { useState } from "react";
import { Card } from "./Card";
import { gbp, usd } from "../lib/format";
import { POOL_STOCKS, smartPortfolioPreview } from "../lib/smartPortfolio.mjs";
import type { AnyObj } from "../lib/types";

const COLORS = ["#38bdf8", "#a78bfa", "#fbbf24", "#34d399", "#fb7185"];

export function SmartPortfolioPanel({ data, plan, connected }: {
  data: AnyObj; plan: AnyObj; connected: boolean;
}) {
  const [weight, setWeight] = useState(2);
  const [selected, setSelected] = useState<string[]>([...POOL_STOCKS]);
  const preview = smartPortfolioPreview({ data, plan, connected, weight, selected });
  const money = (n: number | null) => n === null ? "—" :
    preview.rate === null ? usd(n) : gbp(n * preview.rate);
  const cash = preview.availableUsd ?? 0;
  let angle = 0;
  const slices = preview.rows.filter(row => row.targetUsd > 0).map(row => {
    const start = angle;
    angle += cash > 0 ? 360 * row.targetUsd / cash : 0;
    return `${COLORS[POOL_STOCKS.indexOf(row.symbol)]} ${start}deg ${angle}deg`;
  });
  const donut = `conic-gradient(${[...slices, `#334155 ${Math.min(angle, 360)}deg 360deg`].join(", ")})`;
  return <Card title="Smart Portfolio" wide>
    <p className="notice">Planning only — this pool does not place orders, change live limits or modify your holdings.</p>
    <div className="actions" role="group" aria-label="Stocks in the proposed pool">
      {POOL_STOCKS.map((symbol, index) => <label key={symbol} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
        <input type="checkbox" checked={selected.includes(symbol)}
          onChange={e => setSelected(previous => e.target.checked ? [...previous, symbol] : previous.filter(s => s !== symbol))} />
        <span style={{ color: COLORS[index] }}>{symbol}</span>
      </label>)}
    </div>
    <label style={{ display: "block", margin: "16px 0" }}>
      Target share of free cash per selected stock: <b>{weight}%</b>
      <input type="range" min={0.5} max={20} step={0.5} value={weight}
        onChange={e => setWeight(Number(e.target.value))} style={{ display: "block", width: "100%" }} />
    </label>
    {!preview.verified && <p className="notice loss">Current account and protected cash snapshot unavailable. No funded estimate shown.</p>}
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
        <div><span>New pool stocks</span><b>{preview.rows.filter(row => !row.existing).length}</b></div>
        <div><span>Illustrative profit at +2% net</span><b>{money(preview.verified ? preview.hypotheticalProfitUsd : null)}</b></div>
        <div><span>Current live stock limit / free slots</span><b>{preview.liveLimit ?? "—"} / {preview.availableSlots ?? "—"}</b></div>
      </div>
    </div>
    <div className="table-wrap"><table>
      <thead><tr><th>Stock</th><th>Scenario target</th><th>Existing live plan</th><th>Latest available gate status</th></tr></thead>
      <tbody>{preview.rows.map(row => <tr key={row.symbol}>
        <td><b style={{ color: COLORS[POOL_STOCKS.indexOf(row.symbol)] }}>{row.symbol}</b></td>
        <td>{money(preview.verified ? row.targetUsd : null)}</td>
        <td>{money(row.livePlanUsd)}</td><td>{row.status}</td>
      </tr>)}
      {!preview.rows.length && <tr><td colSpan={4}>Select stocks to preview.</td></tr>}</tbody>
    </table></div>
    <p className="muted">Targets are hypothetical, before entry costs and not risk-approved trade sizes. The existing live planner retains its risk cap, scanner gates, cash and ownership limits. A +2% net outcome is an illustration, not a new sell rule or guaranteed profit.</p>
  </Card>;
}
