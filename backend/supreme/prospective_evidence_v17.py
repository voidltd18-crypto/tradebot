"""Research-only prospective evidence contract. No I/O, broker or production hook.

A new prospective development stream begins after the sealed Nov–Dec 2026
period. A hash proves record integrity, not that provider data is truthful.
"""
from datetime import date,datetime,timedelta
import re
from .portfolio import time,number
from .liquidity_v14 import NY,digest

START=datetime(2027,1,1,tzinfo=NY)
SCHEMA="supreme-prospective-v1"
HEX=re.compile(r"^[0-9a-f]{64}$")
REQUIRED=("momentum_5m_pct","momentum_15m_pct","relative_volume","range_position",
          "spread_pct","displayed_size_imbalance","benchmark_momentum_pct")

def sha(s):
    if not isinstance(s,str) or not HEX.fullmatch(s):raise ValueError("Invalid source digest")
    return s

def session(at,sessions):
    t=at.astimezone(NY)
    close=sessions.get(t.date().isoformat())
    return close is not None and t>=START and 570<=t.hour*60+t.minute<close

def plan(universe,sessions,calendar_sha,feature_spec_sha,protocol_sha):
    if not isinstance(universe,list) or not universe or universe!=sorted(set(universe)) or any(not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}",s) for s in universe):
        raise ValueError("Universe must be frozen sorted unique symbols")
    if not isinstance(sessions,dict) or not sessions:raise ValueError("Missing session calendar")
    for key,close in sessions.items():
        d=date.fromisoformat(key)
        if key!=d.isoformat() or d<START.date() or d.weekday()>=5 or type(close) is not int or not 601<=close<=960:
            raise ValueError("Outside prospective session calendar")
    return dict(schema=SCHEMA,universe=universe,sessions=sessions,calendar_sha256=sha(calendar_sha),
                universe_sha256=digest(universe),feature_spec_sha256=sha(feature_spec_sha),
                protocol_sha256=sha(protocol_sha),development_start=START.isoformat(),
                required_features=list(REQUIRED),entry_offset=1,exit_offset=31,
                actual_fills=False,actual_costs=False,promotion_eligible=False)

def decision(manifest,record):
    if manifest!=plan(manifest["universe"],manifest["sessions"],manifest["calendar_sha256"],manifest["feature_spec_sha256"],manifest["protocol_sha256"]):
        raise ValueError("Unrecognized research manifest")
    if record["manifest_sha256"]!=digest(manifest):raise ValueError("Manifest changed")
    at=time(record["decision_at"]);floor=at.replace(second=0,microsecond=0)
    if not session(at,manifest["sessions"]) or not session(floor+timedelta(minutes=31),manifest["sessions"]):raise ValueError("Outside prospective research session")
    if record["symbol"] not in manifest["universe"]:raise ValueError("Outside frozen universe")
    if record["stream"]!="research_only":raise ValueError("Not isolated research")
    features=record["features"]
    if set(features)!=set(REQUIRED):raise ValueError("Feature membership mismatch")
    for k,v in features.items():
        if set(v)!={"event_at","available_at","status","value","source","source_sha256"}:raise ValueError("Unexpected feature fields")
        event,available=time(v["event_at"]),time(v["available_at"])
        if not event<=available<=at:raise ValueError("Future information")
        if v["status"]=="valid":
            val=number(v["value"])
            if k in ("spread_pct","relative_volume") and val<0:raise ValueError("Negative liquidity value")
            if k=="range_position" and not 0<=val<=1:raise ValueError("Range position outside [0,1]")
            if k=="displayed_size_imbalance" and not -1<=val<=1:raise ValueError("Invalid displayed imbalance")
        elif v["status"]=="missing" and v["value"] is None:pass
        else:raise ValueError("Invalid feature status")
        if not isinstance(v["source"],str) or not v["source"]:raise ValueError("Unknown source")
        sha(v["source_sha256"])
        # Current quote fields must use a recent observed event; missing remains missing.
        if k in ("spread_pct","displayed_size_imbalance") and v["status"]=="valid" and at-event>timedelta(seconds=5):
            raise ValueError("Stale predecision quote")
    # One canonical immutable record; reject embedded outcome or execution fields.
    if set(record)!={"manifest_sha256","decision_at","symbol","stream","features"}:raise ValueError("Unexpected decision fields")
    return digest(record)

def quote(q,target):
    if q["status"]=="missing":
        if set(q)!={"status"}:raise ValueError("Invalid missing reference")
        return None
    if q["status"]!="valid":raise ValueError("Unknown quote status")
    if set(q)!={"status","event_at","available_at","bid","ask","bid_size","ask_size","source_sha256"}:raise ValueError("Unexpected quote fields")
    event,available=time(q["event_at"]),time(q["available_at"])
    if not target-timedelta(seconds=5)<=event<=available<=target:raise ValueError("Stale/future quote")
    b,a,bs,asz=map(number,(q["bid"],q["ask"],q["bid_size"],q["ask_size"]))
    if not 0<b<=a or min(bs,asz)<=0:raise ValueError("Invalid quote")
    sha(q["source_sha256"])
    return b,a

def label(manifest,record,outcome):
    if set(outcome)!={"decision_sha256","symbol","label_at","entry_target","exit_target","entry","exit"}:raise ValueError("Unexpected outcome fields")
    ident=decision(manifest,record)
    if outcome["decision_sha256"]!=ident or outcome["symbol"]!=record["symbol"]:raise ValueError("Decision identity mismatch")
    t=time(record["decision_at"]).replace(second=0,microsecond=0)
    start,end=t+timedelta(minutes=1),t+timedelta(minutes=31)
    if time(outcome["label_at"])<=end:raise ValueError("Premature label")
    if time(outcome["entry_target"])!=start or time(outcome["exit_target"])!=end:raise ValueError("Wrong horizon")
    entry,exit=quote(outcome["entry"],start),quote(outcome["exit"],end)
    y=float(100*(exit[0]/entry[1]-1)) if entry is not None and exit is not None else None
    return dict(decision_sha256=ident,entry_ok=entry is not None,exit_ok=exit is not None,quote_return_pct=y,
                feature_complete=all(v["status"]=="valid" for v in record["features"].values()),
                actual_fills=False,actual_costs=False,promotion_eligible=False)
