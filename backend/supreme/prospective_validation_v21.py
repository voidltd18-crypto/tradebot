"""Frozen January research-only ingestion and chronological pilot.
No broker API, database connection, trading action or holdout access.
"""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
from math import sqrt, isfinite
from pathlib import Path
from statistics import mean

from . import prospective_capture_v19 as c
from .portfolio import time

DIGEST=c.contract.digest
MANIFEST_SHA=DIGEST(c.MANIFEST)
DATES=sorted(c.MANIFEST["sessions"])
TRAIN_DATES=DATES[:10]
TEST_DATES=DATES[10:]
SPLIT=c.slots(date.fromisoformat(TEST_DATES[0]))[0]
CLOSE=c.slots(date.fromisoformat(DATES[-1]))[-1].replace(hour=16,minute=0)
FEATURES=c.contract.REQUIRED
SPEC=dict(version="v21",manifest_sha256=MANIFEST_SHA,train_dates=TRAIN_DATES,
          test_dates=TEST_DATES,features=list(FEATURES),ridge_penalty=.1,
          clip_z=5.,min_train_rows=200,min_train_days=8,
          selected="top1 with stress forecast > 0.5 percentage points",
          extra_cost_pct=[0.,.2,.5],min_intended=50,min_resolved_days=15,
          max_symbol_share=.4,min_complete_candidate_coverage=.9,
          missing_outcome="unresolved, no substitution or zero-return imputation",
          outcome="entry displayed ask to exit displayed bid, NOT an actual fill",
          purpose="prospective development pilot; no promotion or holdout opening")
SPEC_SHA=DIGEST(SPEC)
FILES=("bars","pre_quote","decisions","decision_commit","entry_quote","exit_quote","labels","missed")
PLAN=dict(manifest=c.MANIFEST,protocol=c.PROTOCOL,features=c.FEATURE_SPEC,calendar=c.CALENDAR)

def replay(t,raw,asof):
    """Verify exact recorder output. Missing exit cannot erase a committed pick."""
    if not set(raw)<=set(FILES):raise ValueError("Unexpected evidence")
    if "missed" in raw:
        m=raw["missed"]
        if time(m["target"])!=t or not t-timedelta(seconds=15)<=time(m["observed_at"])<=asof:
            raise ValueError("Missed slot chronology mismatch")
    for k,kind,target in (("bars","bars",t),("pre_quote","quotes",t),
            ("entry_quote","quotes",t+timedelta(minutes=1)),("exit_quote","quotes",t+timedelta(minutes=31))):
        if k not in raw:continue
        r=raw[k]
        if set(r)!={"kind","source","requested_at","available_at","body","sha256"}:
            raise ValueError("Receipt fields mismatch")
        c.check(r,kind,target)  # validates source and digest; late response stays missing
        requested,available=time(r["requested_at"]),time(r["available_at"])
        if not target-timedelta(seconds=20)<=requested<target or not requested<=available<=asof:
            raise ValueError("Receipt chronology mismatch")
    ds=None
    if "decisions" in raw:
        if not {"bars","pre_quote"}<=raw.keys():raise ValueError("Missing decision inputs")
        d=raw["decisions"]
        started=time(d["persist_started_at"])
        if not max(t,time(raw["bars"]["available_at"]),time(raw["pre_quote"]["available_at"]))<=started<=asof:
            raise ValueError("Decision persistence chronology mismatch")
        rebuilt=c.build_decisions(t,raw["bars"],raw["pre_quote"])
        if d["decisions"]!=rebuilt:raise ValueError("Decision replay mismatch")
        if "decision_commit" in raw:
            commit=raw["decision_commit"]
            committed=time(commit["committed_at"])
            if commit["decisions_sha256"]!=DIGEST(rebuilt) or not started<=committed< t+timedelta(seconds=57) or committed>asof:
                raise ValueError("Commit chronology mismatch")
            if "entry_quote" in raw and committed>=time(raw["entry_quote"]["requested_at"]):
                raise ValueError("Entry request predates commitment")
            ds=rebuilt
    elif "decision_commit" in raw:raise ValueError("Commit without decisions")
    if any(k in raw for k in ("entry_quote","exit_quote","labels")) and ds is None:
        raise ValueError("Outcome without a committed decision")
    if "exit_quote" in raw and "entry_quote" not in raw:raise ValueError("Exit without entry receipt")
    labels=None
    if "labels" in raw:
        if not {"entry_quote","exit_quote"}<=raw.keys() or not raw["labels"]:raise ValueError("Label inputs missing")
        labels=raw["labels"]; at=time(labels[0]["outcome"]["label_at"])
        if not max(time(raw["entry_quote"]["available_at"]),time(raw["exit_quote"]["available_at"]))<=at<=asof:
            raise ValueError("Label receipt chronology mismatch")
        if c.build_labels(t,ds,raw["entry_quote"],raw["exit_quote"],at)!=labels:
            raise ValueError("Label replay mismatch")
    if "missed" in raw and (ds is not None or labels is not None):raise ValueError("Conflicting missed slot")
    by_id={v["outcome"]["decision_sha256"]:v for v in labels or []}
    rows=[]
    for d in ds or []:
        ident=d["decision_sha256"]; rec=d["record"]
        f=rec["features"]
        x=[float(f[k]["value"]) for k in FEATURES] if all(f[k]["status"]=="valid" for k in FEATURES) else None
        lab=by_id.get(ident)
        rows.append(dict(t=c.stamp(t),symbol=rec["symbol"],decision_sha256=ident,x=x,
                         y=lab["verification"]["quote_return_pct"] if lab else None,
                         label_at=lab["outcome"]["label_at"] if lab else None))
    return rows, "complete" if labels is not None else "partial"

def snapshot(folder,asof):
    """Full planned grid; no reads from outside the frozen January paths."""
    folder=Path(folder); entries=[]; evidence=[]; rows=[]
    for day in DATES:
        plan=folder/day/"plan.json"
        for t in c.slots(date.fromisoformat(day)):
            entry=dict(slot_at=c.stamp(t),day=day)
            slot=folder/day/t.astimezone(c.NY).strftime("%H%M")
            # Allow a two-minute persistence grace before sealing a completed slot.
            if asof<t+timedelta(minutes=33):
                entries.append(dict(entry,status="pending"));continue
            if not slot.exists():
                entries.append(dict(entry,status="missing"));continue
            if not plan.is_file() or json.loads(plan.read_text())!=PLAN:
                raise ValueError("Frozen plan mismatch")
            raw={k:json.loads((slot/(k+".json")).read_text()) for k in FILES if (slot/(k+".json")).is_file()}
            rs,status=replay(t,raw,asof)
            envelope=dict(manifest_sha256=MANIFEST_SHA,slot_at=c.stamp(t),status=status,raw=raw)
            sha=DIGEST(envelope)
            entries.append(dict(entry,status=status,evidence_sha256=sha))
            evidence.append(dict(envelope,sha256=sha));rows.extend(rs)
    counts=dict(Counter(e["status"] for e in entries))
    audit=dict(manifest_sha256=MANIFEST_SHA,spec_sha256=SPEC_SHA,asof=c.stamp(asof),slots=entries,
               planned_slots=len(entries),planned_decisions=len(entries)*len(c.UNIVERSE),
               counts={k:counts.get(k,0) for k in ("pending","missing","partial","complete")},
               committed_decisions=len(rows),complete_features=sum(r["x"] is not None for r in rows),
               resolved_quotes=sum(r["y"] is not None for r in rows),
               actual_fills=False,actual_costs=False,promotion_eligible=False,holdout_accessed=False)
    return dict(audit=audit,audit_sha256=DIGEST(audit),evidence=evidence),rows

def solve(a,b):
    """Small deterministic pivoted Gaussian elimination, no external dependency."""
    rows=[list(r)+[v] for r,v in zip(a,b)]; n=len(b)
    for j in range(n):
        p=max(range(j,n),key=lambda i:abs(rows[i][j]))
        rows[j],rows[p]=rows[p],rows[j]
        v=rows[j][j]
        if abs(v)<1e-12:raise ValueError("Singular fit")
        rows[j]=[x/v for x in rows[j]]
        for i in range(n):
            if i==j:continue
            v=rows[i][j];rows[i]=[x-v*y for x,y in zip(rows[i],rows[j])]
    return [r[-1] for r in rows]

def local_day(r):return time(r["t"]).astimezone(c.NY).date().isoformat()
def scaled(x,m,s):return [max(-5.,min(5.,(v-a)/b)) for v,a,b in zip(x,m,s)]

def fit(rows):
    train=[r for r in rows if local_day(r) in TRAIN_DATES and r["x"] is not None and r["y"] is not None
           and r["label_at"] is not None and time(r["label_at"])<SPLIT]
    n=len(train);days=len({local_day(r) for r in train})
    if n<SPEC["min_train_rows"] or days<SPEC["min_train_days"]:
        return None,dict(n=n,days=days,reason="insufficient_training_evidence")
    m=[mean(r["x"][i] for r in train) for i in range(len(FEATURES))]
    s=[sqrt(mean((r["x"][i]-v)**2 for r in train)) or 1. for i,v in enumerate(m)]
    x=[[1.]+scaled(r["x"],m,s) for r in train];y=[r["y"] for r in train]
    p=len(x[0]);a=[[sum(z[i]*z[j] for z in x)/n+(.1 if i==j and i else 0.) for j in range(p)] for i in range(p)]
    b=[sum(z[i]*v for z,v in zip(x,y))/n for i in range(p)]
    model=dict(mean=m,scale=s,weights=solve(a,b),n=n,days=days,latest_train_label=max(r["label_at"] for r in train))
    if not all(isfinite(v) for v in model["weights"]):raise ValueError("Nonfinite model")
    return model,dict(n=n,days=days)

def score(r,model):return sum(a*b for a,b in zip([1.]+scaled(r["x"],model["mean"],model["scale"]),model["weights"]))

def choose(rows,model):
    # Ranking never checks the outcome or its presence.
    groups=defaultdict(list)
    for r in rows:
        if local_day(r) in TEST_DATES and r["x"] is not None and model is not None:
            groups[r["t"]].append(dict(r,forecast=score(r,model)))
    return [min(v,key=lambda r:(-r["forecast"],r["symbol"])) for _,v in sorted(groups.items())]

def metrics(picks):
    resolved=[r for r in picks if r["y"] is not None]
    days=len({local_day(r) for r in resolved});n=len(picks)
    avg=mean(r["y"] for r in resolved) if resolved else None
    counts=Counter(r["symbol"] for r in picks)
    return dict(intended=n,resolved=len(resolved),unresolved=n-len(resolved),resolved_days=days,
                symbol_counts=dict(counts),max_symbol_share=max(counts.values(),default=0)/n if n else 0.,
                mean_quote_return_pct=avg,mean_net_pct={str(k):avg-k if avg is not None else None for k in SPEC["extra_cost_pct"]},
                 actual_fills=False,actual_costs=False)

def evaluate(folder,asof):
    if asof<CLOSE:raise ValueError("Pilot evaluation remains locked until final January session closes")
    archive,rows=snapshot(folder,asof); audit=archive["audit"]
    model,train=fit(rows);picks=choose(rows,model)
    high=[r for r in picks if r["forecast"]>.5]
    selected=metrics(high);features=sum(r["x"] is not None for r in rows if local_day(r) in TEST_DATES)
    planned=len(TEST_DATES)*len(c.HOURS)*len(c.UNIVERSE)
    blocks=["prospective_development_only","independent_minimum_15_dates_not_possible_in_nine_date_test"]
    if model is None:blocks.append("insufficient_training_evidence")
    if features/planned<.9:blocks.append("candidate_coverage")
    if selected["intended"]<50:blocks.append("insufficient_intended_count")
    if selected["resolved_days"]<15:blocks.append("insufficient_resolved_dates")
    if selected["unresolved"]:blocks.append("unresolved_selected_quotes")
    if selected["max_symbol_share"]>.4:blocks.append("symbol_concentration")
    if selected["mean_net_pct"]["0.5"] is None or selected["mean_net_pct"]["0.5"]<=0:blocks.append("stress_cost_expectancy")
    return dict(spec_sha256=SPEC_SHA,audit_sha256=archive["audit_sha256"],train=train,model=model,
                test_planned_candidates=planned,test_feature_candidates=features,
                candidate_coverage=features/planned,test_planned_slots=len(TEST_DATES)*len(c.HOURS),
                top1=metrics(picks),stress_threshold=selected,no_trade=dict(intended=0,return_pct=0.),
                picks=[{k:r[k] for k in ("t","symbol","decision_sha256","forecast","y")} for r in picks],
                blocks=blocks,development_gate_pass=False,promotion_eligible=False,holdout_accessed=False,
                actual_fills=False,actual_costs=False)

def literal(s):return "'"+str(s).replace("'","''")+"'"
def jsql(x):return literal(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False))+"::jsonb"

def sql_export(archive):
    """An explicit, isolated, additive transaction; no DB login or credential I/O."""
    audit=archive["audit"]; sha=archive["audit_sha256"]
    if DIGEST(audit)!=sha or audit["manifest_sha256"]!=MANIFEST_SHA or audit["spec_sha256"]!=SPEC_SHA:
        raise ValueError("Archive integrity")
    expected={e["slot_at"]:e.get("evidence_sha256") for e in audit["slots"] if "evidence_sha256" in e}
    if len(archive["evidence"])!=len(expected):raise ValueError("Evidence count")
    lines=["BEGIN;","SET LOCAL standard_conforming_strings=on;",
        "DO $$ BEGIN IF current_database() <> 'supreme_research' THEN RAISE EXCEPTION 'isolated database required'; END IF; END $$;",
        "CREATE TEMP TABLE v21_stage (LIKE supreme.prospective_v21_evidence INCLUDING DEFAULTS) ON COMMIT DROP;"]
    seen=set()
    for e in archive["evidence"]:
        raw={k:v for k,v in e.items() if k!="sha256"}
        if DIGEST(raw)!=e["sha256"] or expected.get(e["slot_at"])!=e["sha256"] or e["slot_at"] in seen or e["manifest_sha256"]!=MANIFEST_SHA:
            raise ValueError("Evidence integrity")
        seen.add(e["slot_at"])
        lines.append("INSERT INTO v21_stage(manifest_sha256,slot_at,evidence_sha256,envelope) VALUES ("+
                     ",".join((literal(MANIFEST_SHA),literal(e["slot_at"]),literal(e["sha256"]),jsql(raw)))+");")
    lines.extend(["INSERT INTO supreme.prospective_v21_evidence(manifest_sha256,slot_at,evidence_sha256,envelope) SELECT manifest_sha256,slot_at,evidence_sha256,envelope FROM v21_stage ON CONFLICT DO NOTHING;",
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM v21_stage s LEFT JOIN supreme.prospective_v21_evidence d USING(manifest_sha256,slot_at) WHERE d.evidence_sha256 IS DISTINCT FROM s.evidence_sha256 OR d.envelope IS DISTINCT FROM s.envelope) THEN RAISE EXCEPTION 'immutable slot conflict'; END IF; END $$;",
        "INSERT INTO supreme.prospective_v21_audits(audit_sha256,audit) VALUES ("+literal(sha)+","+jsql(audit)+") ON CONFLICT DO NOTHING;",
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM supreme.prospective_v21_audits WHERE audit_sha256="+literal(sha)+" AND audit="+jsql(audit)+") THEN RAISE EXCEPTION 'immutable audit conflict'; END IF; END $$;",
        "COMMIT;"])
    return "\n".join(lines)+"\n"

def main():
    p=argparse.ArgumentParser();p.add_argument("--archive-folder");p.add_argument("--check-plan",action="store_true")
    p.add_argument("--evaluate",action="store_true");p.add_argument("--export-sql");a=p.parse_args()
    if a.check_plan:
        print(json.dumps(dict(spec=SPEC,spec_sha256=SPEC_SHA),sort_keys=True));return
    if not a.archive_folder:p.error("--archive-folder required")
    asof=c.now()
    if asof<c.contract.START:raise SystemExit("Prospective data collection has not started; no export or evaluation")
    archive,_=snapshot(a.archive_folder,asof)
    if a.export_sql:
        import os
        os.umask(0o077)
        with Path(a.export_sql).open("x") as f:f.write(sql_export(archive))
    print(json.dumps(evaluate(a.archive_folder,asof) if a.evaluate else archive["audit"],allow_nan=False))

if __name__=="__main__":main()
