import { useState } from "react";
import { Card } from "../components/Card";
import { TradeReplayModal, type ReplayTarget } from "../components/TradeReplayModal";
import { gbp, pct, tone, usd, positionQuantity, isSmallCryptoResidual } from "../lib/format";
import type { AnyObj, PositionStyleFn } from "../lib/types";
import { stockExitView } from "../lib/stockExitDisplay.mjs";

export function PositionsPage({ positions, portfolioView, rate, positionGlowStyle, authToken }: { positions: AnyObj[]; portfolioView?: AnyObj; rate: number; positionGlowStyle: PositionStyleFn; authToken: string }) {
  const [replay, setReplay] = useState<ReplayTarget | null>(null);
  const verifiedHoldings = !portfolioView?.active || portfolioView.positionsVerified;
  const showUsd = (value: any) => value == null || !Number.isFinite(Number(value)) ? "—" : usd(value);
  const liveMoney = (value: any) => value == null || !Number.isFinite(Number(value)) ? "—" :
    portfolioView?.active && portfolioView.rate == null ? usd(value) : gbp(Number(value) * rate);
  const cryptoPositions = positions.filter(position => position.assetClass === "crypto");
  const otherPositions = positions.filter(position => position.assetClass !== "crypto");
  return <>
    <Card title="Open Positions — Best to Worst">
      <p className="muted">Live holdings and automatic sell targets. Prices and estimated profits are not confirmed sales.</p>
      <div className="position-list">{otherPositions.map((position) => {
        const exit = stockExitView(position);
        return <article className="position" key={position.symbol} style={positionGlowStyle(position)}>
          <div><h3>{position.symbol}</h3>
            <p>Qty {positionQuantity(position)} · Buy price {showUsd(position.entry)} · Current {showUsd(position.price)}</p>
            <p>Value <b>{liveMoney(position.marketValue)}</b> / {showUsd(position.marketValue)}</p>
            {exit && <><p>Automatic sell target <b style={{color:"#fde047"}}>{showUsd(exit.targetPrice)}</b></p>
              <p>Price gap to target <b>{showUsd(exit.priceRemaining)}{exit.percentRemaining != null ? " ("+pct(exit.percentRemaining)+")" : ""}</b></p>
              <p>Est. profit at target <b>{liveMoney(exit.estimatedNetPnlAtTarget)}</b></p>
              {exit.health && <><p>Stock health <b>{exit.health.state}</b></p><p className="muted">{exit.health.reason}</p></>}</>}
          </div>
          <div className="position-side"><b className={tone(position.pnl)}>Price P&L {liveMoney(position.pnl)} / {showUsd(position.pnl)} / {position.pnlPct == null ? "—" : pct(position.pnlPct)}</b>
            <b>{exit?.state ?? "Exit details unavailable"}</b>
            {exit && <><span>{exit.reason}</span><p>Est. current P&L after costs {liveMoney(exit.estimatedNetPnl)}</p></>}
            <div className="position-actions"><button onClick={() => setReplay({ mode:"live",symbol:String(position.symbol) })}>View Chart</button></div>
          </div>
        </article>;
      })}{!otherPositions.length && <p className="muted">{verifiedHoldings ? "No open stock positions." : "Broker holdings temporarily unverified — waiting for refresh."}</p>}</div>
    </Card>
    {cryptoPositions.length > 0 && <Card title="Crypto Holdings">
      <p className="muted">Read-only Alpaca holdings.</p>
      <div className="position-list">{cryptoPositions.map(position => (
        <article className="position" key={position.symbol} style={positionGlowStyle(position)}>
          <div><h3>{position.symbol}</h3><p>Qty {positionQuantity(position)}</p></div>
          <b>{liveMoney(position.marketValue)}</b>
        </article>
      ))}</div>
    </Card>}
    <TradeReplayModal target={replay} authToken={authToken} onClose={() => setReplay(null)}
      livePosition={positions.find(p => p.symbol === replay?.symbol)}
      holdingsVerified={portfolioView?.active === true && portfolioView.positionsVerified === true}
      snapshotAt={portfolioView?.checkedAt} rate={portfolioView?.rate ?? null} />
  </>;
}
