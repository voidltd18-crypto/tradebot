"""Exploratory execution-timing diagnostic, not a trading policy.

Uses fixed October candidates, raw minute-bar opens, and only regular-session
timestamps. No orders, network calls, broker fills, or test-period data.
The matched cohort is retrospective and must not be used as a live filter.
"""
import json
import sys
from datetime import timedelta, time as clock
from decimal import Decimal
from itertools import product
from zoneinfo import ZoneInfo
from .portfolio import time, number

DELAYS = (1, 5, 15)
HOLDS = (15, 30, 60)
COSTS = (Decimal("0"), Decimal("0.10"), Decimal("0.20"), Decimal("0.50"))
START, END = time("2026-10-01T00:00:00Z"), time("2026-11-01T00:00:00Z")
NY = ZoneInfo("America/New_York")

def regular(t):
    local = t.astimezone(NY)
    return START <= t < END and local.weekday() < 5 and clock(9,30) <= local.time() < clock(16)

def point(at, offset):
    return at.replace(second=0, microsecond=0) + timedelta(minutes=offset)

def gross(entry, exit):
    a, b = number(entry), number(exit)
    if min(a,b) <= 0:
        raise ValueError("Nonpositive price")
    return (b/a-1)*100

def mean(values):
    return float(sum(values)/len(values)) if values else None

def analyze(candidates, bars, prior_bars=()):
    prices = {}
    for b in bars:
        key = (b["symbol"], time(b["bar_at"]))
        if key in prices:
            raise ValueError("Duplicate market bar")
        price = number(b["open"])
        if price <= 0:
            raise ValueError("Nonpositive open")
        prices[key] = price
    prior = {}
    for b in prior_bars:
        key = (b["symbol"], time(b["bar_at"]))
        if key in prior:
            raise ValueError("Duplicate prior bar")
        prior[key] = number(b["close"])
        if prior[key] <= 0:
            raise ValueError("Nonpositive close")
    seen = set()
    groups = {}
    rules = tuple(product(DELAYS,HOLDS))
    for r in candidates:
        ident = (r["rule"], r["decision_id"])
        if ident in seen:
            raise ValueError("Duplicate decision")
        seen.add(ident)
        at = time(r["decision_at"])
        if not START <= at < END:
            raise ValueError("Decision outside exploratory period")
        result = {}
        for d,h in rules:
            entry, exit = point(at,d), point(at,d+h)
            a,b=prices.get((r["symbol"],entry)),prices.get((r["symbol"],exit))
            # Do not infer a fill from a bar outside the regular session.
            if not regular(entry) or not regular(exit) or entry.astimezone(NY).date()!=exit.astimezone(NY).date():
                result[(d,h)] = ("outside_session",None)
            elif a is None or b is None:
                result[(d,h)] = ("missing_bar",None)
            else:
                result[(d,h)] = ("matched",gross(a,b))
        groups.setdefault(r["rule"],[]).append((r,result))
    out={}
    for rule, records in sorted(groups.items()):
        paired=[(r,res) for r,res in records if all(s=="matched" for s,_ in res.values())]
        timing=[]
        for d,h in rules:
            available=[res[(d,h)][1] for _,res in records if res[(d,h)][0]=="matched"]
            vals=[res[(d,h)][1] for _,res in paired]
            timing.append(dict(delay_min=d,hold_min=h,available=len(available),
                missing_bars=sum(res[(d,h)][0]=="missing_bar" for _,res in records),
                outside_session=sum(res[(d,h)][0]=="outside_session" for _,res in records),
                paired_n=len(vals),available_gross_pct=mean(available),paired_gross_pct=mean(vals),
                paired_cost_stress={str(c):mean([v-c for v in vals]) for c in COSTS},
                paired_wins_after_020=sum(v>Decimal("0.20") for v in vals)))
        attr=[]
        bridge=[]
        for r,_ in records:
            if r["status"]!="matched":
                continue
            old=gross(r["decision_price"],r["refetched_checkpoint_close"])
            entry=gross(r["entry_open"],r["refetched_checkpoint_close"])
            final=gross(r["entry_open"],r["exit_open"])
            attr.append((old,entry-old,final-entry,final,final-old))
            prior_at=point(time(r["decision_at"]),-1)
            before=prior.get((r["symbol"],prior_at))
            if before is not None and regular(prior_at):
                mid=gross(before,r["refetched_checkpoint_close"])
                bridge.append((mid-old,entry-mid,entry-old,
                               gross(r["decision_price"],before),
                               gross(before,r["entry_open"])))

        out[rule]=dict(chosen=len(records),paired_n=len(paired),
            paired_dates=len({r["decision_at"][:10] for r,_ in paired}),
            attribution=dict(n=len(attr),checkpoint_gross_pct=mean([a[0] for a in attr]),
                entry_effect_pp=mean([a[1] for a in attr]),exit_effect_pp=mean([a[2] for a in attr]),
                final_gross_pct=mean([a[3] for a in attr]),combined_effect_pp=mean([a[4] for a in attr])),
            prior_close_bridge=dict(n=len(bridge),
                decision_to_prior_effect_pp=mean([b[0] for b in bridge]),
                prior_to_entry_effect_pp=mean([b[1] for b in bridge]),
                entry_effect_pp=mean([b[2] for b in bridge]),
                prior_vs_decision_price_pct=mean([b[3] for b in bridge]),
                entry_vs_prior_price_pct=mean([b[4] for b in bridge])),
            timing=timing)
    return dict(period="2026-10",exploratory=True,promotion_eligible=False,actual_fills=False,
                actual_costs=False,independent_provider=False,portfolio_replay=False,results=out)

if __name__=="__main__":
    data=json.load(sys.stdin)
    print(json.dumps(analyze(data["candidates"],data["bars"],data.get("prior_bars",[])),allow_nan=False))
