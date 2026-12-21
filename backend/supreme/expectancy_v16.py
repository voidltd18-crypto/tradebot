"""Research-only same-horizon symbol expectancy from frozen quote archives.
Chronological, outcome-blind symbol/day deduplication; no live hooks or holdout.
"""
import json
from pathlib import Path
from hashlib import sha256
from collections import Counter,defaultdict
from datetime import timedelta
from statistics import mean
from . import regime_replay_v6 as v6,market_replay_v7 as v7
from .market_intelligence_v7 import sample
from .quote_timing_v4 import OFFSETS,OUTER_SHA
from .broad_training import SHA,UNIVERSE
from .liquidity_v14 import validate,CUTOFFS,END,NY,digest,summary
from .portfolio import time,number
from .regime_v6 import spread
from .regime_portfolio_v6 import portfolio,gate

V14_SHA="5b2315392b190664dcb64da19dbfb25d0a31bcb70c8fcacf43e426bb4bebaa83"
MODES=("all","original_approved","supported","raw_stress","shrunk_positive","shrunk_stress")
SHRINK=10
MIN_SYMBOL=5

def compact_rows(cohort,folder,version,used):
    hashes,skip=(v6.HASHES,3) if version==6 else (v7.HASHES,5)
    lookup={str(r["decision_id"]):r for r in cohort}
    out=[];coverage=Counter()
    for key,h in hashes.items():
        txt=(folder/f"v{version}_compact_{key}.txt").read_text()
        if sha256(txt.encode()).hexdigest()!=h:raise ValueError("Compact hash mismatch")
        fold=key if version==6 else key[:-1]
        expected={"inner":27,"sep":42,"oct":24}[fold] if version==6 else 20
        lines=txt.split(";")
        if len(lines)!=expected:raise ValueError("Wrong compact block size")
        for line in lines:
            f=line.split(",");i=f[0]
            if i in used or len(f[skip:])!=len(OFFSETS):raise ValueError("Duplicate or malformed candidate")
            used.add(i);r=lookup[i]
            quotes={}
            for o,pair in zip(OFFSETS,f[skip:]):
                if pair=="-":q={"status":"missing"}
                else:
                    bid,ask=pair.split("/");q=dict(status="valid",bid=bid,ask=ask);spread(q)
                coverage[q["status"]]+=1
                quotes[o]=q
            out.append(make_row(r|dict(fold=fold),quotes[1],quotes[31],f"v{version}"))
    if coverage != (Counter(valid=452,missing=13) if version==6 else Counter(valid=580,missing=20)):
        raise ValueError("Unexpected compact coverage")
    return out

def make_row(r,entry,exit,source):
    t=time(r["decision_at"]);f=r["fold"];floor=t.replace(second=0,microsecond=0)
    a,b=floor+timedelta(minutes=1),floor+timedelta(minutes=31)
    upper={"inner":CUTOFFS["sep"],"sep":CUTOFFS["oct"],"oct":END}.get(f)
    if not upper or not CUTOFFS[f]<=t<a<b<upper or r["symbol"] not in UNIVERSE:
        raise ValueError("Outside frozen development")
    for at in (a,b):
        m=at.astimezone(NY)
        if not 570<=m.hour*60+m.minute<960:raise ValueError("Outside regular session")
    if r["original_decision"] not in ("APPROVED","REJECTED"):raise ValueError("Unknown scanner decision")
    en=entry["status"]=="valid";ex=exit["status"]=="valid"
    y=float(100*(number(exit["bid"])/number(entry["ask"])-1)) if en and ex else None
    return dict(decision_id=str(r["decision_id"]),symbol=r["symbol"],decision_at=t.isoformat(),
                original_decision=r["original_decision"],fold=f,source=source,
                entry_ok=en,exit_ok=ex,exit_at=b.isoformat(),y=y)

def load(folder):
    folder=Path(folder);cohort=json.loads((folder/"broad_cohort.json").read_text())
    if len(cohort)!=1925 or digest(cohort)!=SHA:raise ValueError("Scanner cohort mismatch")
    used=set();a=compact_rows(cohort,folder,6,used)
    if digest(sorted([r["decision_id"] for r in a if r["fold"]!="inner"],key=int))!=OUTER_SHA:raise ValueError("V6 IDs mismatch")
    expected=sample(cohort,set(used))
    b=compact_rows(cohort,folder,7,used)
    for f in expected:
        if [r["decision_id"] for r in b if r["fold"]==f]!=[str(r["decision_id"]) for r in expected[f]]:raise ValueError("V7 plan mismatch")
    e=json.loads((folder/"v14_evidence.json").read_text());plan,q=validate(e)
    if e["evidence_sha256"]!=V14_SHA:raise ValueError("V14 evidence mismatch")
    c=[]
    for r in plan:
        i=r["decision_id"]
        if i in used:raise ValueError("Overlap in quote plans")
        used.add(i);c.append(make_row(r,q[f"{i}:1"],q[f"{i}:31"],"v14"))
    rows=a+b+c
    if len(rows)!=393 or len(used)!=393:raise ValueError("Wrong corpus count")
    return rows

def dedup(rows):
    """Earliest observed scanner decision per symbol and NY date, even if missing."""
    seen=set();out=[]
    for r in sorted(rows,key=lambda r:(time(r["decision_at"]),int(r["decision_id"]))):
        k=r["symbol"],time(r["decision_at"]).astimezone(NY).date()
        if k not in seen:out.append(r);seen.add(k)
    return out

def train(rows,cutoff):
    prior=[r for r in rows if time(r["exit_at"])<cutoff]
    known=[r for r in prior if r["y"] is not None]
    days={time(r["decision_at"]).astimezone(NY).date() for r in known}
    m=dict(prior=len(prior),resolved=len(known),unresolved=len(prior)-len(known),
           dates=len(days),global_mean=mean(r["y"] for r in known) if known else None,
           last_exit=max((r["exit_at"] for r in known),default=None),symbols={})
    if len(known)<30 or len(days)<10:return m
    by=defaultdict(list)
    for r in known:by[r["symbol"]].append(r["y"])
    for s,v in sorted(by.items()):
        n=len(v);raw=mean(v)
        m["symbols"][s]=dict(n=n,raw=raw,shrunk=(sum(v)+SHRINK*m["global_mean"])/(n+SHRINK),supported=n>=MIN_SYMBOL)
    return m

def select(r,mode,m):
    p=m["symbols"].get(r["symbol"],{});supported=p.get("supported",False)
    wanted={"all":True,"original_approved":r["original_decision"]=="APPROVED","supported":supported,
            "raw_stress":supported and p["raw"]>.5,
            "shrunk_positive":supported and p["shrunk"]>0,
            "shrunk_stress":supported and p["shrunk"]>.5}[mode]
    admitted=wanted and r["entry_ok"]
    return dict(decision_id=r["decision_id"],symbol=r["symbol"],decision_at=r["decision_at"],fold=r["fold"],source=r["source"],
                intended=wanted,admitted=admitted,reason=mode if admitted else "missing_entry_quote" if wanted else "filter_abstain",
                entry_offset=1 if admitted else None,exit_offset=31 if admitted else None,quote_return_pct=r["y"] if admitted else None,
                expected_quote_return_pct=p.get("shrunk"),prior_symbol_samples=p.get("n",0))

def evaluate(raw):
    rows=dedup(raw);paths={k:[] for k in MODES};folds=[]
    for f in ("sep","oct"):
        m=train(rows,CUTOFFS[f]);test=[r for r in rows if r["fold"]==f]
        p={k:[select(r,k,m) for r in test] for k in MODES}
        for k in MODES:paths[k]+=p[k]
        folds.append(dict(fold=f,model=m,metrics={k:summary(v) for k,v in p.items()}))
    pooled={k:summary(v) for k,v in paths.items()}
    result=dict(corpus_sha256=digest(raw),dedup_sha256=digest(rows),
                raw_n=len(raw),dedup_n=len(rows),raw_sources=dict(Counter(r["source"] for r in raw)),
                dedup_sources=dict(Counter(r["source"] for r in rows)),
                coverage={f:dict(n=len(s),entry_valid=sum(r["entry_ok"] for r in s),
                                 complete=sum(r["y"] is not None for r in s)) for f in ("inner","sep","oct")
                                 if (s:=[r for r in rows if r["fold"]==f])},
                folds=folds,paths=paths,pooled=pooled,
                portfolio={k:portfolio(v) for k,v in paths.items()},actual_fills=False,actual_costs=False,
                holdout_accessed=False,promotion_eligible=False,independent_dates=False)
    g=gate(result,"shrunk_stress")
    if pooled["shrunk_stress"]["missing_entry"]:g["blocks"].append("missing_entry_reference")
    g["blocks"].append("reused_development_dates")
    g["development_gate_pass"]=not g["blocks"]
    result["gate"]=g
    return result

if __name__=="__main__":
    import sys
    print(json.dumps(evaluate(load(sys.argv[1])),allow_nan=False))
