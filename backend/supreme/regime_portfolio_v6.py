"""Offline path portfolio with settlement-equity drawdown, not mark-to-market."""
from datetime import timedelta
from collections import Counter
from .portfolio import number,time,Candidate,simulate

def realized_drawdown(candidates, cost, capital=1000, positions=5):
    """Drawdown of settlement-only realized equity; not intratrade marks."""
    start=number(capital);slot=start/positions;cash=start;equity=start;peak=start;dd=number(0);opened={}
    def settle(until):
        nonlocal cash,equity,peak,dd
        timestamps=sorted({c.outcome_at for c in opened.values() if c.outcome_at is not None and c.outcome_at<until})
        for t in timestamps:
            for symbol,c in list(opened.items()):
                if c.outcome_at!=t:continue
                proceeds=max(number(0),slot*(1+(c.gross_return_pct-number(cost))/100));cash+=proceeds;equity+=proceeds-slot;del opened[symbol]
            peak=max(peak,equity);dd=max(dd,100*(peak-equity)/peak)
    for c in sorted(candidates,key=lambda c:(c.decision_at,c.decision_id)):
        settle(c.decision_at)
        if c.symbol in opened or len(opened)>=positions or cash<slot:continue
        cash-=slot;opened[c.symbol]=c
    settle(time("2026-11-01T00:00:00Z"))
    return dict(settlement_drawdown_pct=str(dd),settlement_equity=str(equity),actual_mark_to_market_drawdown=None)

def portfolio(paths):
    rows=[r for r in paths if r["admitted"]]; candidates=[]
    for r in rows:
        floor=time(r["decision_at"]).replace(second=0,microsecond=0)
        val=r["quote_return_pct"]
        candidates.append(Candidate(r["decision_id"],r["symbol"],floor+timedelta(minutes=r["entry_offset"]),
                    floor+timedelta(minutes=r["exit_offset"]) if val is not None else None,number(val) if val is not None else None))
    return {str(c):simulate(candidates,time("2026-11-01T00:00:00Z"),cost_pct=str(c))|realized_drawdown(candidates,c) for c in (.2,.5)}

def gate(result,name):
    m=result["pooled"][name];r=[x for x in result["paths"][name] if x["admitted"]]
    symbols=Counter(x["symbol"] for x in r);n=len(r);share=max(symbols.values(),default=0)/n if n else 0.
    active=sum(f["metrics"][name]["selected"]>0 for f in result["folds"])
    blocks=[]
    if n<50:blocks.append("insufficient_selected_opportunities")
    if m["days"]<15:blocks.append("insufficient_distinct_days")
    if active<2:blocks.append("insufficient_active_folds")
    if share>.4:blocks.append("symbol_concentration")
    if m["unresolved"]:blocks.append("unresolved_quote_pairs")
    for c in (".2",".5"):
        value=m["costs"]["0"+c]["mean_net_pct"]
        if value is None or value<=0:blocks.append("nonpositive_residual_"+c)
    return dict(selected=n,days=m["days"],active_folds=active,max_symbol_share=share,blocks=blocks,
                development_gate_pass=not blocks,promotion_eligible=False,independent_validation_required=True)
