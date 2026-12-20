"""Offline checkpoint simulation. No broker, network, order or production hooks.

Inputs are scanner decisions selected without outcome knowledge, joined to
provisional historical labels only for settlement. Not a fill simulator.
Missing labels lock capital; never drop a candidate on the basis of its outcome.
"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

D = Decimal

def number(value):
    try:
        n = D(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Invalid number") from exc
    if not n.is_finite():
        raise ValueError("Nonfinite number")
    return n

def time(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Timezone required")
    return dt

@dataclass(frozen=True)
class Candidate:
    decision_id: str
    symbol: str
    decision_at: datetime
    outcome_at: datetime | None = None
    gross_return_pct: Decimal | None = None

    @classmethod
    def from_row(cls, row):
        at = time(row["decision_at"])
        result = row.get("gross_return_pct")
        end = row.get("outcome_bar_at")
        if (result is None) != (end is None):
            raise ValueError("Incomplete outcome pair")
        return cls(str(row["decision_id"]), row["symbol"], at,
                   time(end) if end else None,
                   number(result) if result is not None else None)

def simulate(candidates, cutoff, capital=1000, positions=5, cost_pct="0.20"):
    """Bounded long-only proxy; fixed initial capital per slot; no leverage.

    No same-timestamp exit funding: settlement must strictly precede entry.
    Missing labels or outcomes beyond cutoff remain unvalued, not zero-return.
    Realized P&L excludes open positions; total return/drawdown unknown if open.
    Round-trip cost is an estimate in percentage points of entry notional.
    """
    initial = number(capital)
    cost = number(cost_pct)
    if initial <= 0 or not isinstance(positions, int) or positions < 1 or not 0 <= cost <= 100:
        raise ValueError("Invalid parameters")
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("Timezone required")
    rows = sorted(candidates, key=lambda c: (c.decision_at, c.decision_id))
    seen = set()
    for c in rows:
        if not c.symbol or c.decision_id in seen or c.decision_at.tzinfo is None:
            raise ValueError("Invalid or duplicate decision")
        seen.add(c.decision_id)
        if (c.outcome_at is None) != (c.gross_return_pct is None):
            raise ValueError("Incomplete outcome")
        if c.outcome_at is not None:
            if c.outcome_at <= c.decision_at or not number(c.gross_return_pct).is_finite():
                raise ValueError("Invalid chronology or gross return")
            if number(c.gross_return_pct) < -100:
                raise ValueError("Impossible long return")
    cash = initial
    max_slot = initial / positions
    opened = {}
    realized = D(0)
    settled = wins = entries = skips = 0
    def settle(until):
        nonlocal cash, realized, settled, wins
        for symbol, (c, amount) in sorted(list(opened.items()), key=lambda item: item[0]):
            if c.outcome_at is None or c.outcome_at >= until:
                continue
            net = number(c.gross_return_pct) - cost
            # No simulated borrowing even after a total loss.
            proceeds = max(D(0), amount * (1 + net/100))
            pnl = proceeds - amount
            cash += proceeds
            realized += pnl
            settled += 1
            wins += int(pnl > 0)
            del opened[symbol]
    for c in rows:
        if c.decision_at >= cutoff:
            continue
        settle(c.decision_at)
        if c.symbol in opened or len(opened) >= positions or cash < max_slot:
            skips += 1
            continue
        cash -= max_slot
        opened[c.symbol] = (c, max_slot)
        entries += 1
    settle(cutoff)
    locked = sum((amount for _, amount in opened.values()), D(0))
    return dict(entries=entries, settled=settled, skipped=skips, wins=wins,
                open_unvalued=len(opened), locked_notional=str(locked),
                cash=str(cash), realized_pnl=str(realized),
                total_return_pct=None if opened else str(100*realized/initial),
                cost_pct=str(cost), independent_prices=False, actual_fills=False,
                actual_costs=False, true_drawdown=None)


if __name__ == "__main__":
    import json
    import sys
    rows = json.load(sys.stdin)
    for rule in sorted({r["rule"] for r in rows}):
        candidates = [Candidate.from_row(r) for r in rows if r["rule"] == rule]
        for cost in ("0.10", "0.20", "0.50"):
            print(json.dumps(dict(rule=rule, chosen=len(candidates), **simulate(
                candidates, time("2026-11-01T00:00:00Z"), cost_pct=cost))))

