"""Frozen V14: causal two-feature liquidity ridge. No orders, network, or holdout."""
import hashlib,json,math
from collections import Counter
from datetime import datetime,timedelta
from statistics import mean,pstdev,median
from zoneinfo import ZoneInfo
from .portfolio import number,time
from .regime_v6 import metrics,spread
from .regime_portfolio_v6 import portfolio,gate

PLAN_SHA="37a8ad47fc865b2ae49ec3a4a22de994e9f2ddb64852291fd90a922629b08258"
NY=ZoneInfo("America/New_York")
NAMES=("displayed_size_imbalance","log1p_spread_bps")
FOLDS=("inner","sep","oct")
MODES=("all","approved","rejected","feature_matched","rank_top_quartile","stress")
CUTOFFS={"inner":datetime(2026,7,1,tzinfo=NY),"sep":datetime(2026,9,1,tzinfo=NY),"oct":datetime(2026,10,1,tzinfo=NY)}
END=datetime(2026,11,1,tzinfo=NY)
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def validate(evidence):
    plan=evidence["plan"];q=evidence["quotes"]
    if evidence["plan_sha256"]!=PLAN_SHA or digest(plan)!=PLAN_SHA or len(plan)!=180:raise ValueError("Plan mismatch")
    if digest(q)!=evidence["evidence_sha256"]:raise ValueError("Quote digest mismatch")
    if any(evidence.get(k) is not False for k in ("actual_fills","actual_costs","promotion_eligible","holdout_accessed")):raise ValueError("Evidence provenance mismatch")
    seen=set();keys=set();counts=Counter()
    for r in plan:
        t=time(r["decision_at"]);i=r["decision_id"];floor=t.replace(second=0,microsecond=0)
        f=r["fold"];day=t.astimezone(NY).date();key=(r["symbol"],day)
        if f not in FOLDS or key in seen or r["original_decision"] not in ("APPROVED","REJECTED"):raise ValueError("Invalid sample")
        upper={"inner":CUTOFFS["sep"],"sep":CUTOFFS["oct"],"oct":END}[f]
        if not CUTOFFS[f]<=t<upper:raise ValueError("Wrong chronological fold")
        seen.add(key);counts[f]+=1
        for o in (-1,1,31):
            k=f"{i}:{o}"
            if k in keys or k not in q:raise ValueError("Missing or duplicate target")
            keys.add(k);at=floor+timedelta(minutes=o);local=at.astimezone(NY)
            if not CUTOFFS[f]<=at<upper or not 570<=local.hour*60+local.minute<960:raise ValueError("Outside development session")
            v=q[k]
            if v.get("status")=="valid":
                age=(at-time(v["quote_at"])).total_seconds()
                if not 0<=age<=5 or age!=v["age_seconds"]:raise ValueError("Invalid quote time")
                spread(v)
                if min(number(v["bid_size"]),number(v["ask_size"]))<=0:raise ValueError("Invalid size")
            elif v not in ({"status":"missing"},{"status":"invalid"}):raise ValueError("Unknown status")
    if set(q)!=keys or counts!=Counter(dict.fromkeys(FOLDS,60)):raise ValueError("Evidence membership mismatch")
    return plan,q

def features(q):
    if q["status"]!="valid":return None
    b,a=number(q["bid_size"]),number(q["ask_size"])
    return [float((b-a)/(b+a)),math.log1p(float(spread(q))*100)]

def prepare(evidence):
    plan,q=validate(evidence);rows=[]
    for r in plan:
        i=r["decision_id"];pre,entry,exit=(q[f"{i}:{o}"] for o in (-1,1,31))
        t=time(r["decision_at"]).replace(second=0,microsecond=0)
        entered=entry["status"]=="valid";resolved=entered and exit["status"]=="valid"
        y=float(100*(number(exit["bid"])/number(entry["ask"])-1)) if resolved else None
        mid=float(100*((number(exit["bid"])+number(exit["ask"]))/(number(entry["bid"])+number(entry["ask"]))-1)) if resolved else None
        rows.append(r|dict(x=features(pre),pre_spread_pct=float(spread(pre)) if pre["status"]=="valid" else None,
                           entry_spread_pct=float(spread(entry)) if entered else None,
                           entry_ok=entered,exit_ok=exit["status"]=="valid",y=y,mid_return=mid,
                           exit_at=(t+timedelta(minutes=31)).isoformat()))
    return rows

def fit(rows,cutoff):
    train=[r for r in rows if time(r["exit_at"])<cutoff and r["x"] is not None and r["y"] is not None]
    if len(train)<30 or len({r["decision_at"][:10] for r in train})<5:return None
    a,b=zip(*(r["x"] for r in train));mu=[mean(a),mean(b)];sd=[max(pstdev(a),1e-8),max(pstdev(b),1e-8)]
    m={"mean":mu,"sd":sd}
    X=[vec(r["x"],m) for r in train];Y=[max(-10.,min(10.,r["y"])) for r in train]
    # Standardized ridge, unpenalized intercept via centering clipped training features.
    ux=[mean(col) for col in zip(*X)];uy=mean(Y);xc=[[x[j]-ux[j] for j in range(2)] for x in X]
    reg=.1*len(train)
    aa=sum(x[0]**2 for x in xc)+reg;bb=sum(x[1]**2 for x in xc)+reg;ab=sum(x[0]*x[1] for x in xc)
    ay=sum(x[0]*(y-uy) for x,y in zip(xc,Y));by=sum(x[1]*(y-uy) for x,y in zip(xc,Y))
    det=aa*bb-ab*ab;w=[(ay*bb-by*ab)/det,(by*aa-ay*ab)/det]
    m.update(coeff=[uy-sum(a*b for a,b in zip(w,ux)),*w],n=len(train),last_exit=max(r["exit_at"] for r in train))
    scores=sorted(score(r["x"],m) for r in train)
    m["quartile_cutoff"]=scores[math.ceil(.75*len(scores))-1]
    return m

def vec(x,m):return [max(-5.,min(5.,(v-mu)/sd)) for v,mu,sd in zip(x,m["mean"],m["sd"])]
def score(x,m):return m["coeff"][0]+sum(v*w for v,w in zip(vec(x,m),m["coeff"][1:]))

def select(r,mode,m):
    pred=score(r["x"],m) if m is not None and r["x"] is not None else None
    wanted={"all":True,"approved":r["original_decision"]=="APPROVED","rejected":r["original_decision"]=="REJECTED",
            "feature_matched":r["x"] is not None,
            "rank_top_quartile":pred is not None and pred>=m["quartile_cutoff"],
            "stress":pred is not None and pred>.5}[mode]
    admitted=wanted and r["entry_ok"]
    reason=mode if admitted else "missing_entry_quote" if wanted else "filter_abstain"
    return dict(decision_id=r["decision_id"],symbol=r["symbol"],decision_at=r["decision_at"],fold=r["fold"],
                intended=wanted,admitted=admitted,reason=reason,entry_offset=1 if admitted else None,
                exit_offset=31 if admitted else None,quote_return_pct=r["y"] if admitted else None,
                expected_quote_return_pct=pred)

def summary(paths):
    m=metrics(paths)
    return m|dict(intended=sum(r["intended"] for r in paths),missing_entry=sum(r["intended"] and not r["admitted"] for r in paths))

def evaluate(evidence):
    rows=prepare(evidence);folds=[];paths={k:[] for k in MODES}
    for f in ("sep","oct"):
        cut=CUTOFFS[f];m=fit(rows,cut)
        test=[r for r in rows if r["fold"]==f]
        p={k:[select(r,k,m) for r in test] for k in MODES}
        for k in MODES:paths[k]+=p[k]
        pairs=[(score(r["x"],m),r["y"]) for r in test if m is not None and r["x"] is not None and r["y"] is not None]
        folds.append(dict(fold=f,model=m,metrics={k:summary(v) for k,v in p.items()},
                          diagnostic_prediction_mae=mean(abs(a-b) for a,b in pairs) if pairs else None))
    pooled={k:summary(v) for k,v in paths.items()}
    result=dict(evidence_sha256=evidence["evidence_sha256"],feature_names=NAMES,folds=folds,pooled=pooled,paths=paths,
                portfolio={k:portfolio(v) for k,v in paths.items()},
                all_folds_coverage={f:dict(n=len(sub),pre_valid=sum(r["x"] is not None for r in sub),
                   entry_valid=sum(r["entry_ok"] for r in sub),exit_valid=sum(r["exit_ok"] for r in sub),
                   fully_resolved=sum(r["y"] is not None and r["x"] is not None for r in sub),
                   median_pre_spread_pct=median([r["pre_spread_pct"] for r in sub if r["pre_spread_pct"] is not None]),
                   mean_mid_return_pct=mean([r["mid_return"] for r in sub if r["mid_return"] is not None]),
                   mean_quote_return_pct=mean([r["y"] for r in sub if r["y"] is not None]))
                   for f in FOLDS if (sub:=[r for r in rows if r["fold"]==f])},
                actual_fills=False,actual_costs=False,holdout_accessed=False,promotion_eligible=False)
    g=gate(result,"stress")
    if pooled["stress"]["missing_entry"]:g["blocks"].append("missing_entry_reference")
    g["development_gate_pass"]=not g["blocks"]
    result["gate"]=g
    return result

if __name__=="__main__":
    import sys
    from pathlib import Path
    print(json.dumps(evaluate(json.loads(Path(sys.argv[1]).read_text())),allow_nan=False))
