"""Frozen adaptive exit experiment on V11 forced risk-adjusted entries. Offline only."""
import json
from collections import Counter
from datetime import date,datetime,timedelta
from statistics import mean
from . import downside_v11 as v11
from . import model_v10 as v10
from .portfolio import Candidate, simulate,time,number
from .spaced_training import digest

EXTRA_HASH="86c09f7c3bfa34b37a7e0e0cc40c6ca2b49c1ce121791bee9934c1064aef7ebe"
MODES=("fixed60","fixed30","adaptive")
COSTS=v10.COSTS
# Freeze before obtaining ordered exit paths. No intrabar triggers/fills.
CHECKPOINTS=tuple(range(5,60,5))

def cohort(base,extra):
    if digest(extra)!=EXTRA_HASH:raise ValueError("V11 path digest mismatch")
    rows=v11.prepare(base,extra)
    out=[]
    for a,b in zip(v10.FOLDS,v10.FOLDS[1:]):
        cutoff=datetime(a.year,a.month,a.day,tzinfo=v10.NY)
        ret=v10.fit(rows,cutoff);rm=v11.fit_risk(rows,cutoff)
        test=[r for r in rows if a<=time(r["t"]).astimezone(v10.NY).date()<b]
        paths=v11.choose(test,ret,rm,False)
        for r in paths["risk_adjusted"]:
            out.append(dict(t=r["t"],symbol=r["symbol"],entry=r["entry"],exit60=r["exit"],pre30_range=r["x_risk"][-3],
                score=r["score"],risk=r["risk"],fold=str(a)))
    return out

def sql(rs):
    if not rs or len(rs)>40:raise ValueError("Bounded batch required")
    dates={time(r["t"]).astimezone(v10.NY).date().month for r in rs}
    if len(dates)!=1:raise ValueError("One month per query")
    valid=set(v10.grid())
    for r in rs:
        t=time(r["t"]);s=r["symbol"]
        if (t,s) not in valid or t.astimezone(v10.NY).month<8:raise ValueError("Outside frozen development selection")
    table,sha=("supreme.alpaca_bars_v1",v10.OCT_SHA) if dates=={10} else ("supreme.alpaca_bars_2026_jul_sep_v1",v10.EARLY_SHA)
    vals=",".join("('%s'::timestamptz,'%s')"%(time(r["t"]).isoformat(),r["symbol"]) for r in rs)
    return f"""WITH grid(t,s) AS (VALUES {vals})
SELECT g.t::text AS t,g.s AS symbol,coalesce(p.bars,'[]'::jsonb) AS bars
FROM grid g CROSS JOIN LATERAL (
 SELECT jsonb_agg(jsonb_build_array((extract(epoch FROM (b.bar_at-g.t))/60)::int-1,b.open::text,b.close::text,b.low::text)
 ORDER BY b.bar_at) AS bars FROM {table} b
 WHERE b.sha256='{sha}' AND b.symbol=g.s AND b.bar_at BETWEEN g.t+interval '1 minute' AND g.t+interval '61 minutes'
 AND b.bar_at>='2026-07-01T00:00:00Z'::timestamptz AND b.bar_at<'2026-11-01T00:00:00Z'::timestamptz
) p ORDER BY g.t,g.s"""

def indexed(r,bars):
    d={}
    for arr in bars:
        if len(arr)!=4:raise ValueError("Invalid bar")
        i,o,c,l=arr
        if type(i) is not int or not 0<=i<=60 or i in d:raise ValueError("Unexpected or duplicate minute")
        o,c,l=map(number,(o,c,l))
        if not 0<l<=min(o,c):raise ValueError("Invalid OHLC")
        d[i]=(o,c,l)
    for i,k in ((0,"entry"),(60,"exit60")):
        value=r[k]
        if (i in d)!=(value is not None) or (i in d and d[i][0]!=number(value)):
            raise ValueError("V10 endpoint disagreement")
    return d

def replay(r,d,mode):
    t=time(r["t"])+timedelta(minutes=1)
    out=dict(t=r["t"],symbol=r["symbol"],entry_at=t.isoformat(),mode=mode,entry=r["entry"],exit=None,exit_at=None,
             y=None,mae=None,minutes=None,reason=None,trigger_at=None)
    if 0 not in d:return out|dict(reason="missing_entry")
    entry=d[0][0];off=60 if mode!="fixed30" else 30;reason="fixed60" if mode=="fixed60" else "fixed30" if mode=="fixed30" else "time_cap"
    if mode=="adaptive":
        # Closed-bar observations at entry+5/10/...55, next open with an
        # additional full minute of latency (entry+6/11/...56).
        # No use of same-bar high/low, nor the triggering bar open, to exit.
        peak=0.;previous=0.
        trail=max(.2,min(.6,.35*r["pre30_range"]))
        for k in CHECKPOINTS:
            if k-1 not in d:return out|dict(reason="missing_checkpoint")
            current=float(100*(d[k-1][1]/entry-1))
            peak=max(peak,current)
            if current<=-.6:reason="risk_invalidation"
            elif peak>=.4 and peak-current>=trail:reason="profit_trail"
            elif current>=.2 and current-previous<=-.15:reason="weakening_profit"
            elif k>=30 and current<=0 and current<=previous:reason="stalled_trade"
            else:previous=current;continue
            off=k+1;out["trigger_at"]=(t+timedelta(minutes=k)).isoformat();break
    if off not in d:return out|dict(reason="missing_exit",minutes=off)
    exit=d[off][0];y=float(100*(exit/entry-1))
    # Exit bar OHLC not used; only prior fully-held bars and exit open.
    mae=float(100*(min([entry,exit]+[d[i][2] for i in range(off)])/entry-1)) if all(i in d for i in range(off)) else None
    return out|dict(exit=str(exit),exit_at=(t+timedelta(minutes=off)).isoformat(),y=y,mae=mae,minutes=off,reason=reason)

def metrics(paths):
    entered=[p for p in paths if p["entry"] is not None];resolved=[p for p in entered if p["y"] is not None]
    losses=[p["mae"] for p in resolved if p["mae"] is not None];v=[p["y"] for p in resolved]
    counts=Counter(p["symbol"] for p in entered)
    return dict(selected=len(paths),entered=len(entered),resolved=len(v),missing_entry=len(paths)-len(entered),unresolved=len(entered)-len(v),
        days=len({p["t"][:10] for p in entered}),max_share=max(counts.values(),default=0)/len(entered) if entered else 0,
        gross_mean=mean(v) if v else None,net={str(c):mean(x-c for x in v) if v else None for c in COSTS},
        wins={str(c):sum(x>c for x in v) for c in COSTS},holding_mean=mean(p["minutes"] for p in resolved) if resolved else None,
        mae_known=len(losses),tail_events=sum(x<=-1 for x in losses),mean_mae=mean(losses) if losses else None,worst_mae=min(losses,default=None),
        reasons=dict(Counter(p["reason"] for p in paths)))

def evaluate(rs,evidence):
    valid={(time(r["t"]),r["symbol"]):r for r in rs}
    if len(valid)!=len(rs):raise ValueError("Duplicate selection")
    actual={}
    for e in evidence:
        key=time(e["t"]),e["symbol"]
        if key in actual or key not in valid:raise ValueError("Unexpected evidence")
        actual[key]=indexed(valid[key],e["bars"])
    if set(actual)!=set(valid):raise ValueError("Incomplete cohort")
    folds=[];outer={k:[] for k in MODES};aug_ok=False
    for a in v10.FOLDS[:-1]:
        selected=[r for r in rs if r["fold"]==str(a)]
        paths={k:[replay(r,actual[(time(r["t"]),r["symbol"])],k) for r in selected] for k in MODES}
        m={k:metrics(v) for k,v in paths.items()}
        folds.append(dict(month=str(a),metrics=m))
        if a.month==8:
            aug_ok=v10.qualify(m["adaptive"]) and m["adaptive"]["net"]["0.5"]>m["fixed60"]["net"]["0.5"]
        else:
            for k,v in paths.items():outer[k]+=v
    agg={k:metrics(v) for k,v in outer.items()};paired={}
    ref={p["t"]:p for p in outer["fixed60"]}
    for k in ("fixed30","adaptive"):
        pairs=[(ref[p["t"]],p) for p in outer[k] if p["y"] is not None and ref[p["t"]]["y"] is not None]
        tails=[(a,b) for a,b in pairs if a["mae"] is not None and b["mae"] is not None]
        paired[k]=dict(n=len(pairs),mean_gross_delta=mean(b["y"]-a["y"] for a,b in pairs) if pairs else None,
         improved=sum(b["y"]>a["y"] for a,b in pairs),worse=sum(b["y"]<a["y"] for a,b in pairs),
         tail_matched=len(tails),old_tails=sum(a["mae"]<=-1 for a,b in tails),new_tails=sum(b["mae"]<=-1 for a,b in tails))
    book={}
    for k,ps in outer.items():
        cs=[Candidate(p["t"]+p["symbol"],p["symbol"],time(p["entry_at"]),time(p["exit_at"]) if p["y"] is not None else None,
             number(p["y"]) if p["y"] is not None else None) for p in ps if p["entry"] is not None]
        book[k]={str(c):simulate(cs,time("2026-11-01T00:00:00Z"),cost_pct=str(c)) for c in COSTS}
    m=agg["adaptive"];blocks=["upstream_entry_gate_failed","bar_reference_not_executable"]
    if not aug_ok:blocks.append("august_prequalification_failed")
    if m["entered"]<50:blocks.append("insufficient_admissions")
    if m["days"]<15:blocks.append("insufficient_dates")
    if m["max_share"]>.4:blocks.append("concentration")
    if m["unresolved"] or m["missing_entry"]:blocks.append("unresolved_reference")
    for c,n in m["net"].items():
        if n is None or n<=0:blocks.append("nonpositive_"+c)
    return dict(cohort_sha256=digest(rs),evidence_sha256=digest(evidence),cohort_n=len(rs),
        folds=folds,outer=agg,paired=paired,portfolio=book,paths=outer,
        gate=dict(blocks=blocks,development_gate_pass=False,promotion_eligible=False),
        holdout_accessed=False,actual_fills=False,actual_costs=False,promotion_eligible=False)

if __name__=="__main__":
    import sys
    from pathlib import Path
    print(json.dumps(evaluate(*(json.loads(Path(p).read_text()) for p in sys.argv[1:3])),allow_nan=False))
