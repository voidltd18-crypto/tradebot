"""Development-only October horizon experiment on existing historical SIP bars.
No trading, account state, external I/O, or November–December outcome access.
"""
from datetime import timedelta
from zoneinfo import ZoneInfo
from collections import Counter
from statistics import mean
from decimal import Decimal
from .spaced_training import digest
from .broad_training import SHA
from .alpaca_history import SYMBOLS
from .portfolio import time,number,Candidate,simulate

NY=ZoneInfo("America/New_York")
START=time("2026-10-01T00:00:00Z");END=time("2026-11-01T00:00:00Z")
BAR_SHA="53572cbd02c42029839dd0ea31db76fad90b3eedf2c4d980c34bba9ca221d9a6"
COSTS=(.2,.5)
MODES=("hour","two_hour","session_end","next_open")
RULES=tuple((h,s) for h in ("two_hour","session_end","next_open") for s in ("momentum","reversal"))
# Freeze dates and direction thresholds using only metadata, not returns.
FOLDS=((time("2026-10-09T00:00:00Z"),time("2026-10-22T00:00:00Z")),
       (time("2026-10-22T00:00:00Z"),END))

def sample(cohort):
    if len(cohort)!=1925 or digest(cohort)!=SHA:raise ValueError("Frozen broad cohort mismatch")
    selected=[];seen=set()
    for r in sorted(cohort,key=lambda r:(time(r["decision_at"]),int(r["decision_id"]))):
        t=time(r["decision_at"]);s=r["symbol"];key=(t.astimezone(NY).date(),s)
        if not START<=t<END or s not in SYMBOLS or key in seen:continue
        f=t.replace(second=0,microsecond=0);local=f.astimezone(NY)
        if local.weekday()>=5 or not 570+16<=local.hour*60+local.minute<900+16:continue
        seen.add(key)
        selected.append(dict(**r))
    return selected

def targets(r):
    f=time(r["decision_at"]).replace(second=0,microsecond=0);l=f.astimezone(NY)
    if not START<=f<END or r["symbol"] not in SYMBOLS:raise ValueError("Outside development")
    close=l.replace(hour=15,minute=59,second=0,microsecond=0).astimezone(f.tzinfo)
    # October 2026 US equities regular weekdays are the calendar assumption;
    # missing bar is preserved, never move an exit to a different timestamp.
    nxt=l+timedelta(days=1)
    while nxt.weekday()>=5:nxt+=timedelta(days=1)
    nxt=nxt.replace(hour=9,minute=45,second=0,microsecond=0).astimezone(f.tzinfo)
    ats=dict(old=f-timedelta(minutes=16),recent=f-timedelta(minutes=2),
             entry=f+timedelta(minutes=1),hour=f+timedelta(minutes=61),
             two_hour=f+timedelta(minutes=121),session_end=close,next_open=nxt)
    for k in MODES:
        if ats[k]>=END or ats[k]<=ats["entry"] or (k!="next_open" and ats[k]>close):ats[k]=None
    return ats

def row(r,e):
    """Exact immutable open/close refs. No fill claim; missing endpoints unresolved."""
    ats=targets(r);out=r|{"targets":{k:v.isoformat() if v else None for k,v in ats.items()}}
    if set(e)!=set(ats):raise ValueError("Incomplete target keys")
    vals={k:number(v) if v is not None else None for k,v in e.items()}
    if any(v is not None and v<=0 for v in vals.values()):raise ValueError("Invalid price")
    if any(ats[k] is None and vals[k] is not None for k in ats):raise ValueError("Outside scheduled horizon")
    out["momentum_pct"]=float(100*(vals["recent"]/vals["old"]-1)) if vals["old"] is not None and vals["recent"] is not None else None
    out["prices"]=dict(e)
    return out

def paths(rows,mode,signal="all",cutoff=END):
    if mode not in MODES or signal not in ("all","momentum","reversal"):raise ValueError("Unknown rule")
    out=[]
    for r in rows:
        mom=r["momentum_pct"];t=r["targets"];p=r["prices"];end=time(t[mode]) if t[mode] else None
        reason=None
        if end is None or end>=cutoff:reason="scheduled_outside_fold"
        elif p["entry"] is None:reason="missing_entry"
        elif signal!="all" and (mom is None or (signal=="momentum" and mom<.2) or (signal=="reversal" and mom>-.2)):reason="signal"
        g=None if reason or p[mode] is None else float(100*(number(p[mode])/number(p["entry"])-1))
        out.append(dict(decision_id=r["decision_id"],symbol=r["symbol"],decision_at=r["decision_at"],entry_at=t["entry"],exit_at=t[mode],
             admitted=reason is None,reason=reason or ("unresolved_exit" if g is None else "scheduled_exit"),
             gross_return_pct=g,entry_open=p["entry"],exit_open=p[mode] if reason is None else None,momentum_pct=mom,mode=mode,signal=signal))
    return out

def report(ps):
    a=[p for p in ps if p["admitted"]];v=[p["gross_return_pct"] for p in a if p["gross_return_pct"] is not None]
    syms=Counter(p["symbol"] for p in a)
    return dict(opportunities=len(ps),selected=len(a),resolved=len(v),unresolved=len(a)-len(v),
        days=len({p["decision_at"][:10] for p in a}),max_symbol_share=max(syms.values(),default=0)/len(a) if a else 0,
        skips=dict(Counter(p["reason"] for p in ps if not p["admitted"])),gross_mean_pct=mean(v) if v else None,
        costs={str(c):dict(mean_net_pct=mean(x-c for x in v) if v else None,wins=sum(x>c for x in v)) for c in COSTS})

def qualifies(m):
    v=m["costs"]["0.5"]["mean_net_pct"]
    return m["resolved"]>=15 and m["days"]>=5 and m["unresolved"]==0 and m["max_symbol_share"]<=.4 and v is not None and v>0

def book(ps):
    candidates=[Candidate(str(p["decision_id"]),p["symbol"],time(p["entry_at"]),
                 time(p["exit_at"]) if p["gross_return_pct"] is not None else None,
                 number(p["gross_return_pct"]) if p["gross_return_pct"] is not None else None) for p in ps if p["admitted"]]
    return {str(c):simulate(candidates,END,cost_pct=str(c)) for c in COSTS}

def evaluate(cohort,evidence):
    rs=sample(cohort)
    if set(evidence)!={str(r["decision_id"]) for r in rs}:raise ValueError("Incomplete cohort evidence")
    rows=[row(r,evidence[str(r["decision_id"])]) for r in rs]
    folds=[];allpaths={k:[] for k in (*MODES,"ranked")}
    for start,end in FOLDS:
        train=[r for r in rows if time(r["decision_at"])<start];ev=[r for r in rows if start<=time(r["decision_at"])<end]
        # No training outcome at or beyond test start. Scheduled cutoffs depend on calendar only.
        tr={f"{h}:{s}":report(paths(train,h,s,start)) for h,s in RULES}
        ok=[k for k,m in tr.items() if qualifies(m)]
        chosen=max(ok,key=lambda k:tr[k]["costs"]["0.5"]["mean_net_pct"]) if ok else None
        fp={h:paths(ev,h,cutoff=END) for h in MODES}
        # Earlier evaluation may settle later than its fold end, but not train later fold
        # unless settlement strictly precedes that next fold. At final cutoff no November.
        fp["ranked"]=paths(ev,*chosen.split(":"),cutoff=END) if chosen else [
            dict(decision_id=r["decision_id"],symbol=r["symbol"],decision_at=r["decision_at"],admitted=False,reason="no_qualified_rule",
                 gross_return_pct=None,entry_at=None,exit_at=None) for r in ev]
        for k,ps in fp.items():allpaths[k]+=ps
        folds.append(dict(start=start.isoformat(),end=end.isoformat(),training_n=len(train),evaluation_n=len(ev),training=tr,chosen_rule=chosen,
                          metrics={k:report(ps) for k,ps in fp.items()}))
    pooled={k:report(ps) for k,ps in allpaths.items()};m=pooled["ranked"];active=sum(f["metrics"]["ranked"]["selected"]>0 for f in folds)
    blocks=[]
    if m["selected"]<50:blocks.append("insufficient_admissions")
    if m["days"]<15:blocks.append("insufficient_dates")
    if active<2:blocks.append("insufficient_active_folds")
    if m["max_symbol_share"]>.4:blocks.append("concentration")
    if m["unresolved"]:blocks.append("unresolved")
    for c in COSTS:
        n=m["costs"][str(c)]["mean_net_pct"]
        if n is None or n<=0:blocks.append("nonpositive_"+str(c))
    # Matched diagnostic only: compare identical resolved candidates, not selected policy.
    baseline={p["decision_id"]:p["gross_return_pct"] for p in allpaths["hour"] if p["admitted"] and p["gross_return_pct"] is not None}
    matched={}
    for mode in MODES[1:]:
        ps=[p for p in allpaths[mode] if p["admitted"] and p["gross_return_pct"] is not None and p["decision_id"] in baseline]
        diffs=[p["gross_return_pct"]-baseline[p["decision_id"]] for p in ps]
        matched[mode]=dict(n=len(ps),mean_difference_pp=mean(diffs) if diffs else None,
            better=sum(x>0 for x in diffs),worse=sum(x<0 for x in diffs))
    # Bar proxies by design cannot promote to the executable quote gate.
    return dict(sample_n=len(rs),sample_sha256=digest(rs),bar_source_sha256=BAR_SHA,folds=folds,pooled=pooled,
        paths=allpaths,matched_diagnostics=matched,portfolio={k:book(ps) for k,ps in allpaths.items()},
        gate=dict(blocks=blocks+["bar_reference_not_executable"],development_gate_pass=False,statistical_gate_pass=not blocks,
                  active_folds=active,promotion_eligible=False),holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    p=Path(sys.argv[1])
    c=json.loads((p/"broad_cohort.json").read_text());e=json.loads((p/"v8_evidence.json").read_text())
    if digest(e)!="802940963f17855b7a3fbea9338d5356b42ef6759964fe8d68e438f00bbd60f0":
        raise ValueError("Frozen V8 reference evidence mismatch")
    out=evaluate(c,e);out["evidence_sha256"]=digest(e)
    print(json.dumps(out,allow_nan=False))
