import { useEffect, useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { API_URL, readJson } from "../lib/api";
import { gbp, usd, pct } from "../lib/format";
import { finiteValue, positiveValue, stockExitView, matchingReplayBasis } from "../lib/stockExitDisplay.mjs";
import type { AnyObj } from "../lib/types";

type ReplayTarget = { mode: "live"; symbol: string } | { mode: "closed"; symbol: string; tradeId: number };

const money = (value: unknown) => finiteValue(value) === null ? "—" : usd(value);
const percent = (value: unknown) => finiteValue(value) === null ? "—" : pct(value);
const signedMoney = (value: number | null, rate: number | null) => {
  if (value === null) return "—";
  const sign = value < 0 ? "-" : "+";
  const dollars = sign + usd(Math.abs(value));
  return rate !== null && rate > 0 ? sign + gbp(Math.abs(value) * rate) + " / " + dollars : dollars;
};
const ukTime = (value: any) => {
  const d = new Date(String(value || ""));
  return Number.isFinite(d.getTime()) ? d.toLocaleString("en-GB", {timeZone:"Europe/London", hour:"2-digit", minute:"2-digit", second:"2-digit"}) : "—";
};

export function TradeReplayModal({ target, authToken, onClose, livePosition, holdingsVerified=false, snapshotAt, rate=null }: {
  target: ReplayTarget | null; authToken: string; onClose: () => void; livePosition?: AnyObj;
  holdingsVerified?: boolean; snapshotAt?: string; rate?: number | null;
}) {
  const [result, setResult] = useState<{key:string; payload:AnyObj} | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const targetKey = target ? (target.mode === "live" ? "live:"+target.symbol : "closed:"+target.tradeId) : "";
  const payload = result?.key === targetKey ? result.payload : {};

  useEffect(() => {
    if (!target) return;
    let cancelled = false, inFlight = false;
    let timer: number | undefined;
    let controller: AbortController | undefined;
    setError("");
    async function load() {
      if (inFlight || cancelled || !target) return;
      inFlight = true; setLoading(true);
      controller = new AbortController();
      try {
        const path = target.mode === "live" ? `/trade-replay/live/${encodeURIComponent(target.symbol)}?limit=5000` : `/trade-replay/closed/${target.tradeId}?limit=5000`;
        const res = await fetch(`${API_URL}${path}`, { cache: "no-store", signal:controller.signal, headers: authToken ? { "X-Auth-Token": authToken, "x-api-key": authToken } : {} });
        const json = await readJson(res);
        if (!res.ok || json?.ok === false) throw new Error(json?.message || json?.detail || "Replay unavailable");
        if (!cancelled) { setResult({key:targetKey,payload:json}); setError(""); }
      } catch (e: any) {
        if (!cancelled) setError(e?.message || "Replay unavailable");
      } finally {
        inFlight = false;
        if (!cancelled) setLoading(false);
      }
    }

    load();
    if (target.mode === "live") timer = window.setInterval(load, 5000);
    return () => { cancelled = true; controller?.abort(); if (timer) window.clearInterval(timer); };
  }, [targetKey, authToken]);

  const chart = useMemo(() => (Array.isArray(payload?.points) ? payload.points : []).filter((p: AnyObj) => positiveValue(p.price) !== null).map((p: AnyObj) => ({
    ...p, label:ukTime(p.time), price:p.price
  })), [payload?.points]);

  if (!target) return null;
  const live = target.mode === "live";
  const position = live && holdingsVerified && livePosition?.symbol === target.symbol ? livePosition : undefined;
  const exit = stockExitView(position);
  const session = payload?.session || {};
  const trade = payload?.trade || {};
  const stats = payload?.stats || {};
  const recordedEntry = positiveValue(session.entryPrice) ?? positiveValue(trade.entryPrice) ?? positiveValue(chart[0]?.entry);
  const entry = live ? positiveValue(position?.entry) ?? recordedEntry : positiveValue(trade.entryPrice) ?? recordedEntry;
  const last = chart.at(-1);
  const current = live ? positiveValue(position?.price) : positiveValue(trade.exitPrice);
  const historicalMismatch = !!(position && chart.length && !matchingReplayBasis(position,session));
  const points = historicalMismatch ? [] : chart;
  const pnlPct = live ? finiteValue(position?.pnlPct) : finiteValue(trade.pnlPct) ?? (entry && current ? (current/entry-1)*100 : null);
  const targetPrice = exit?.targetPrice ?? null;

  const yValues = points.map((p: AnyObj) => p.price);
  for (const n of [entry, current, targetPrice]) if (n !== null && n > 0) yValues.push(n);
  let yDomain: [number, number] | [string, string] = ["auto","auto"];
  if (yValues.length) {
    const low = Math.min(...yValues), high = Math.max(...yValues);
    const pad = Math.max((high-low)*.12, (entry ?? high)*.001, .02);
    yDomain = [Math.max(0,low-pad),high+pad];
  }

  const profitReached = exit?.state === "TARGET REACHED — CHECKS REQUIRED";
  const hasExitDetails = !!exit;
  const netTarget = exit ? finiteValue(exit.netTargetPct) : null;
  const estimatedCost = exit ? finiteValue(exit.estimatedCostPct) : null;

  return <div className="replay-backdrop" onMouseDown={onClose}>
    <section className="replay-modal" role="dialog" aria-modal="true" aria-label={`${target.symbol} trade chart`} onMouseDown={(e) => e.stopPropagation()}>
      <div className="replay-header">
        <div><span className="replay-kicker">{live ? "LIVE STOCK POSITION" : "COMPLETED TRADE REPLAY"}</span><h2>{target.symbol} Price Movement</h2></div>
        <button className="replay-close" aria-label="Close trade chart" onClick={onClose}>×</button>
      </div>

      {live && <div className={`trade-exit-summary ${profitReached ? "target-reached" : ""}`}>
        <div className="trade-exit-top">
          <div><small>Automatic sell target</small><strong>{money(targetPrice)}</strong></div>
          <div><b>{exit?.state ?? (holdingsVerified && !position ? "POSITION NO LONGER OPEN" : "EXIT DATA UNAVAILABLE")}</b>
            <p>{exit?.reason ?? (holdingsVerified && !position ? "The broker no longer reports this holding. Check Reports for any completed sale." : "Waiting for verified broker position and exit details.")}</p></div>
        </div>
        {hasExitDetails && <>
          <div className="trade-exit-progress-label"><span>Price progress towards sell target</span><b>{exit.progressPct === null ? "—" : exit.progressPct.toFixed(1)+"%"}</b></div>
          <div className="trade-exit-track" role="progressbar" aria-label="Price progress towards sell target" aria-valuemin={0} aria-valuemax={100} aria-valuenow={exit.progressPct ?? undefined}>
            <div style={{width:`${exit.progressPct ?? 0}%`}} />
          </div>
          <div className="trade-exit-detail-grid">
            <div><span>Price gap to target</span><b>{money(exit.priceRemaining)}{exit.percentRemaining === null ? "" : " ("+pct(exit.percentRemaining)+")"}</b></div>
            <div><span>Latest buyer bid</span><b>{money(exit.currentBid)}</b><small>{exit.bidAt ? "Quote "+ukTime(exit.bidAt)+" UK" : "Waiting for fresh bid"}</small></div>
            <div><span>Est. profit at target</span><b className="profit">{signedMoney(exit.estimatedNetPnlAtTarget,rate)}</b><small>{netTarget === null ? "" : netTarget+"% net target; costs estimated"}</small></div>
          </div>
          {exit?.health && <div className="trade-exit-detail-grid"><div style={{gridColumn:"1/-1"}}><span>Stock health · automatic protective exit</span><b>{exit.health.state}</b><small>{exit.health.reason}</small><small>{exit.health.emergencyPct == null ? "No separate fixed stop. Loss-taking requires confirmed deterioration and live checks." : "Emergency loss trigger: "+exit.health.emergencyPct+"%. Execution price is not guaranteed."}</small></div></div>}
          <p className="trade-exit-note">A sell may be submitted when the buyer bid reaches the target and broker checks pass. A price crossing is not a confirmed sale. {exit?.health ? "Confirmed technical deterioration can also trigger a loss-taking limit sale." : "No automatic stop-loss or trailing exit is used for this stock policy."}</p>
        </>}
      </div>}

      <div className="replay-stats trade-replay-stats">
        <div><span>{position ? "Buy price (broker)" : "Recorded entry"}</span><b>{money(entry)}</b></div>
        <div><span>{live ? "Current price (broker)" : "Actual exit price"}</span><b>{money(current)}</b></div>
        <div><span>Peak recorded</span><b>{historicalMismatch ? "—" : money(positiveValue(stats.peak))}</b></div>
        <div><span>{live ? "Current price change (gross)" : "Recorded return"}</span><b className={pnlPct !== null && pnlPct < 0 ? "loss" : "profit"}>{percent(pnlPct)}</b></div>
        {live && <div><span>Est. current P&L after {estimatedCost === null ? "assumed" : estimatedCost+"%"} costs</span><b className={(exit?.estimatedNetPnl ?? 0) < 0 ? "loss" : "profit"}>{signedMoney(exit?.estimatedNetPnl ?? null,rate)}</b></div>}
      </div>
      {live && <p className="muted replay-snapshot-note">Broker snapshot: {position && snapshotAt ? ukTime(snapshotAt)+" UK" : "unverified"} · Chart records observed prices, not guaranteed executable bids.</p>}
      {historicalMismatch && <p className="notice">Waiting for a recording matching the current broker entry price.</p>}
      {loading && !points.length && !historicalMismatch && <p className="muted">Loading recorded movement…</p>}
      {error && <p className="notice loss">Chart history: {error}</p>}
      {!loading && !error && !points.length && !historicalMismatch && <p className="notice">{payload?.message || "No recorded price points yet."}</p>}

      {points.length > 0 && <>
        <div className="replay-chart clear-replay-chart">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{top:14,right:24,bottom:8,left:8}}>
              <CartesianGrid strokeDasharray="3 3" stroke="#263450"/>
              <XAxis dataKey="label" stroke="#94a3b8" minTickGap={28}/>
              <YAxis stroke="#94a3b8" domain={yDomain as any} allowDataOverflow={false} tickFormatter={(v) => usd(v)}/>
              <Tooltip labelFormatter={(label) => `Time ${label}`} formatter={(value:any) => [money(value),"Recorded price"]}/>
              {entry !== null && <ReferenceLine y={entry} stroke="#38bdf8" strokeDasharray="6 5" label={{value:`Buy price ${usd(entry)}`,fill:"#7dd3fc",position:"insideTopLeft"}}/>}
              {live && targetPrice !== null && <ReferenceLine y={targetPrice} stroke="#facc15" strokeDasharray="6 5" label={{value:`SELL TARGET ${usd(targetPrice)}`,fill:"#fde047",position:"insideTopRight"}}/>}
              {!live && current !== null && <ReferenceLine y={current} stroke="#facc15" strokeDasharray="6 5" label={{value:`Actual exit ${usd(current)}`,fill:"#fde047",position:"insideTopRight"}}/>}
              <Line type="monotone" dataKey="price" stroke="#22c55e" strokeWidth={3} dot={false} isAnimationActive={false}/>
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div className="replay-footer">
          <span>{points.length} recorded prices · latest {ukTime(last?.time)} UK{live ? " · refresh 5 seconds" : ""}</span>
          <span>{session.startedAt ? `Recording since ${new Date(session.startedAt).toLocaleString("en-GB",{timeZone:"Europe/London"})} UK` : ""}</span>
        </div>
      </>}
    </section>
  </div>;
}

export type { ReplayTarget };
