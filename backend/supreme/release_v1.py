"""SUPREME V1 research/shadow integration.

Reuses the frozen V19/V21/V22 contract unchanged. No broker orders, production
settings, fee assumptions changed, or access to November–December holdout.
"""
import argparse
from datetime import date, timedelta
import json
import os
from math import isfinite

from . import prospective_capture_v19 as c
from . import prospective_validation_v21 as v
from . import prospective_capture_v22 as r
from .portfolio import time

TRAIN_END=c.slots(date.fromisoformat(v.TRAIN_DATES[-1]))[-1].replace(hour=16,minute=0)
SHA=v.MANIFEST_SHA
FLAGS=dict(actual_fills=False,actual_costs=False,promotion_eligible=False,
           order_execution=False,holdout_accessed=False)

def model_envelope(rows):
    """Exact V21 training protocol, with training-only row identities."""
    if any(v.local_day(x) not in v.TRAIN_DATES for x in rows):
        raise ValueError("Non-training row supplied")
    model,train=v.fit(rows)
    return dict(manifest_sha256=SHA,spec_sha256=v.SPEC_SHA,training_sha256=v.DIGEST(rows),
                model=model,train=train,**FLAGS)

def decision_envelope(t,raw,model,asof):
    # Refuse label/exit/entry data for current slot even if supplied by caller.
    if set(raw)!={"bars","pre_quote","decisions","decision_commit"}:
        raise ValueError("Only committed pre-entry features permitted")
    if not r.planned(t) or not t<=asof<t+timedelta(seconds=57):
        raise ValueError("Outside committed decision window")
    rows,_=v.replay(t,raw,asof)
    if len(rows)!=len(c.UNIVERSE):raise ValueError("Incomplete decision identity set")
    day=t.astimezone(c.NY).date().isoformat()
    if model is not None:
        if model["manifest_sha256"]!=SHA or model["spec_sha256"]!=v.SPEC_SHA:
            raise ValueError("Model lineage mismatch")
        if not TRAIN_END<=time(model["prepared_at"])<v.SPLIT or time(model["prepared_at"])>asof:
            raise ValueError("Model not frozen before test")
    m=model["model"] if model and day in v.TEST_DATES else None
    scores=[]
    for row in rows:
        forecast=v.score(row,m) if m is not None and row["x"] is not None else None
        if forecast is not None and not isfinite(forecast):raise ValueError("Nonfinite forecast")
        scores.append(dict(symbol=row["symbol"],decision_sha256=row["decision_sha256"],
                           features_complete=row["x"] is not None,forecast_quote_return_pct=forecast,
                           forecast_net_base_pct=forecast-.2 if forecast is not None else None,
                           forecast_net_stress_pct=forecast-.5 if forecast is not None else None))
    valid=[x for x in scores if x["forecast_quote_return_pct"] is not None]
    top=min(valid,key=lambda x:(-x["forecast_quote_return_pct"],x["symbol"])) if valid else None
    selected=top if top is not None and top["forecast_quote_return_pct"]>.5 else None
    reason=("training_observation_only" if day in v.TRAIN_DATES else
            "frozen_model_unavailable" if m is None else "no_complete_features" if top is None else
            "below_frozen_stress_threshold" if selected is None else "shadow_reference_only")
    return dict(manifest_sha256=SHA,spec_sha256=v.SPEC_SHA,slot_at=c.stamp(t),
                decision_sha256=raw["decision_commit"]["decisions_sha256"],
                model_sha256=model["model_sha256"] if model else None,
                candidates=scores,top1=top,stress_candidate=selected,
                action="observe_only" if selected else "abstain",reason=reason,
                exit_reference_at=c.stamp(t+timedelta(minutes=31)),**FLAGS)

class ShadowStore(r.Store):
    def model(self):
        row=self.conn.execute("""SELECT model_sha256,envelope,prepared_at FROM supreme.release_v1_model
            WHERE manifest_sha256=%s AND spec_sha256=%s""",(SHA,v.SPEC_SHA)).fetchone()
        if row is None:return None
        sha,body,at=row
        if v.DIGEST(body)!=sha:raise ValueError("Frozen model digest mismatch")
        return dict(body,model_sha256=sha,prepared_at=c.stamp(at))
    def prepare_model(self):
        existing=self.model()
        if existing is not None:return existing
        if not TRAIN_END<=c.now()<v.SPLIT:raise ValueError("Model freeze window closed or not reached")
        # Single bounded read for only the predeclared January training slots.
        keys=[t for d in v.TRAIN_DATES for t in c.slots(date.fromisoformat(d))]
        source=self.conn.execute("""SELECT slot_at,kind,payload_sha256,payload,recorded_at
            FROM supreme.prospective_v22_events WHERE manifest_sha256=%s AND slot_at=ANY(%s)
            AND recorded_at<%s ORDER BY slot_at,recorded_at,kind""",(SHA,keys,v.SPLIT)).fetchall()
        slots={}
        for t,kind,digest,payload,at in source:
            if t not in keys or v.DIGEST(payload)!=digest:raise ValueError("Training receipt integrity")
            raw,stamps=slots.setdefault(t,({},{}))
            if kind in raw:raise ValueError("Duplicate training receipt")
            raw[kind]=payload;stamps[kind]=at
        rows=[]
        for t,(raw,stamps) in sorted(slots.items()):
            verified,_=r.verify_db(t,raw,stamps,c.now());rows.extend(verified)
        body=model_envelope(rows);sha=v.DIGEST(body)
        self.conn.execute("""INSERT INTO supreme.release_v1_model(manifest_sha256,spec_sha256,model_sha256,envelope)
            VALUES(%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING""",
            (SHA,v.SPEC_SHA,sha,json.dumps(body,allow_nan=False)))
        stored=self.model()
        if stored is None or stored["model_sha256"]!=sha:raise RuntimeError("Frozen model mismatch")
        return stored
    def put(self,t,phase,kind,raw):
        at=super().put(t,phase,kind,raw)
        if kind=="decision_commit":
            # Actual decision-time scoring, after durable features, BEFORE entry.
            # Late or failed acknowledgement aborts the phase; no trade/no retry.
            envelope=decision_envelope(t,self.load(t),self.model(),c.now())
            self.conn.execute("""INSERT INTO supreme.release_v1_shadow(manifest_sha256,slot_at,decision_sha256,envelope_sha256,envelope)
               VALUES(%s,%s,%s,%s,%s::jsonb)""",
               (SHA,t,envelope["decision_sha256"],v.DIGEST(envelope),json.dumps(envelope,allow_nan=False)))
        return at
    def evaluate_shadow(self):
        if c.now()<v.CLOSE:raise ValueError("Evaluation still locked")
        model=self.model();picks=[];top=[];count=0;unresolved_slots=0
        for day in v.TEST_DATES:
            for t in c.slots(date.fromisoformat(day)):
                row=self.conn.execute("""SELECT decision_sha256,envelope_sha256,envelope,recorded_at
                   FROM supreme.release_v1_shadow WHERE manifest_sha256=%s AND slot_at=%s""",(SHA,t)).fetchone()
                if row is None:continue
                dsha,sha,body,at=row
                if v.DIGEST(body)!=sha or not t<=at<t+timedelta(seconds=57):
                    raise ValueError("Recorded shadow digest or chronology")
                raw=self.load(t)
                pre={k:raw[k] for k in ("bars","pre_quote","decisions","decision_commit")}
                rebuilt=decision_envelope(t,pre,model,at)
                if rebuilt!=body or rebuilt["decision_sha256"]!=dsha:
                    raise ValueError("Recorded shadow decision mismatch")
                refs,_=v.replay(t,raw,c.now())
                by_id={x["decision_sha256"]:x for x in refs}
                for key,dest in (("top1",top),("stress_candidate",picks)):
                    if body[key] is not None:
                        d=body[key];label=by_id[d["decision_sha256"]]
                        dest.append(dict(t=c.stamp(t),symbol=d["symbol"],y=label["y"]))
                count+=1
                unresolved_slots+=int("labels" not in raw)
        return dict(planned_slots=45,recorded_slots=count,unrecorded_slots=45-count,
                    recorded_slots_without_labels=unresolved_slots,recorded_top1=v.metrics(top),
                    recorded_stress=v.metrics(picks),**FLAGS)
    def status(self):
        row=self.conn.execute("""SELECT
          (SELECT count(*) FROM supreme.prospective_v22_claims WHERE manifest_sha256=%s),
          (SELECT count(*) FROM supreme.prospective_v22_events WHERE manifest_sha256=%s AND kind='labels'),
          (SELECT count(*) FROM supreme.release_v1_shadow WHERE manifest_sha256=%s),
          (SELECT count(*) FROM supreme.release_v1_shadow WHERE manifest_sha256=%s AND envelope->>'action'='observe_only')""",(SHA,SHA,SHA,SHA)).fetchone()
        model=self.model()
        return dict(release="SUPREME V1",claims=row[0],labeled_slots=row[1],decision_slots=row[2],
                    shadow_candidates=row[3],planned_slots=95,planned_decisions=950,
                    model_frozen=model is not None,model_trained=bool(model and model["model"]),
                    production_execution="locked",**FLAGS)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--scheduled",action="store_true");p.add_argument("--prepare-model",action="store_true")
    p.add_argument("--status",action="store_true");p.add_argument("--evaluate",action="store_true")
    a=p.parse_args()
    if sum((a.scheduled,a.prepare_model,a.status,a.evaluate))!=1:p.error("Choose exactly one mode")
    now=c.now()
    chosen=r.scheduled(now) if a.scheduled else None
    if a.scheduled and chosen is None:print("Outside capture window; no requests");return
    if a.prepare_model and not TRAIN_END<=now<v.SPLIT:raise SystemExit("Model freeze window not open")
    if a.evaluate and now<v.CLOSE:raise SystemExit("Evaluation window not reached")
    if a.scheduled and not all(os.environ.get(k) for k in ("APCA_API_KEY_ID","APCA_API_SECRET_KEY")):
        raise SystemExit("Existing market data credentials missing")
    try:
        with r.connect() as conn:
            s=ShadowStore(conn)
            if a.status:out=s.status()
            elif a.prepare_model:
                m=s.prepare_model();out=dict(model_sha256=m["model_sha256"],train=m["train"],**FLAGS)
            elif a.evaluate:out=dict(offline_replay=r.audit(s,c.now(),True),recorded_shadow=s.evaluate_shadow(),**FLAGS)
            else:
                t,phase=chosen
                if phase=="entry" and t==v.SPLIT and s.model() is None:
                    s.prepare_model()
                out=dict(result=r.entry(s,t) if phase=="entry" else r.exit_phase(s,t),**FLAGS)
        print(json.dumps(out,allow_nan=False))
    except Exception as e:
        raise SystemExit("SUPREME stopped safely: "+type(e).__name__) from None

if __name__=="__main__":main()
