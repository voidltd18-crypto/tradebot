"""Bounded, market-data-only prospective recorder. Never call a trading API.

January 2027 pilot, existing SIP entitlement only. No automatic deployment,
database connection, account endpoints, or historical backfill of missed slots.
"""
import argparse
from datetime import date, datetime, time as hm, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import time as wall
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

from . import prospective_evidence_v17 as contract
from .portfolio import number, time

NY=contract.NY
UNIVERSE=sorted(("GOOG","KO","MSFT","INTC","F","MARA","SAIL","CMG","NFLX","PPL"))
BENCHMARKS=("QQQ","SPY")
SYMBOLS=sorted(UNIVERSE+list(BENCHMARKS))
HOURS=(10,11,12,13,14)
CALENDAR_SOURCE="https://www.nyse.com/trade/hours-calendars"
CALENDAR={"source":CALENDAR_SOURCE,"checked":"2026-12-21","sessions":{
    date(2027,1,n).isoformat():960 for n in range(1,32)
    if date(2027,1,n).weekday()<5 and n not in (1,18)}}
FEATURE_SPEC={
    "bar_feed":"sip","adjustment":"raw","bar_time":"minute-open; bars through target-2m only",
    "momentum_5m_pct":"100*(close(t-2)/close(t-7)-1)",
    "momentum_15m_pct":"100*(close(t-2)/close(t-17)-1)",
    "relative_volume":"sum volume t-16..t-2 divided by sum t-31..t-17",
    "range_position":"(close(t-2)-session low)/(session high-session low); .5 when flat",
    "spread_pct":"100*(ask-bid)/mid",
    "displayed_size_imbalance":"(bid_size-ask_size)/(bid_size+ask_size)",
    "benchmark_momentum_pct":"mean SPY and QQQ 15-minute momentum; both required",
    "missing":"no interpolation; exact completed bars; quote age <=5s; availability before target"}
PROTOCOL={"version":"v19_prospective_capture_1","session_slots":"10:05,11:05,12:05,13:05,14:05 New York",
          "entry_offset_minutes":1,"exit_offset_minutes":31,"universe":UNIVERSE,
          "max_requests_per_slot":4,"max_requests_per_day":20,"receipt_clock":"local UTC wall clock after response read",
          "purpose":"new prospective development evidence only; no trained or promoted strategy",
          "late_capture":"missed slots explicit, no retrospective repair","quote_feed":"sip"}
MANIFEST=contract.plan(UNIVERSE,CALENDAR["sessions"],contract.digest(CALENDAR),
                       contract.digest(FEATURE_SPEC),contract.digest(PROTOCOL))

def now():return datetime.now(timezone.utc)
def stamp(t):return t.astimezone(timezone.utc).isoformat()
def slots(day):
    if day.isoformat() not in MANIFEST["sessions"]:raise ValueError("Outside frozen January sessions")
    return [datetime.combine(day,hm(h,5),NY) for h in HOURS]

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise RuntimeError("Redirect refused")

def receipt(kind,requested,available,body):
    if kind not in ("bars","quotes") or available<requested:raise ValueError("Invalid receipt")
    r=dict(kind=kind,source="alpaca_sip",requested_at=stamp(requested),available_at=stamp(available),body=body)
    return dict(r,sha256=contract.digest(r))

def download(kind,target):
    # The live collector is deliberately unusable during the sealed holdout.
    if now()<contract.START or target.astimezone(NY).date().isoformat() not in MANIFEST["sessions"]:
        raise RuntimeError("Outside frozen prospective calendar")
    start=now()
    if not target-timedelta(seconds=20)<=start<target or start.astimezone(NY).date()!=target.astimezone(NY).date():
        raise ValueError("Request outside bounded capture window")
    key,secret=os.environ.get("APCA_API_KEY_ID"),os.environ.get("APCA_API_SECRET_KEY")
    if not key or not secret:raise RuntimeError("Existing market-data credentials unavailable")
    params={"symbols":",".join(SYMBOLS),"feed":"sip"}
    if kind=="bars":
        local=target.astimezone(NY)
        params.update(timeframe="1Min",start=local.replace(hour=9,minute=30).isoformat(),
                      end=(target-timedelta(minutes=2)).isoformat(),adjustment="raw",asof="-",limit=10000,sort="asc")
        url="https://data.alpaca.markets/v2/stocks/bars"
    elif kind=="quotes":url="https://data.alpaca.markets/v2/stocks/quotes/latest"
    else:raise ValueError("Unknown market-data endpoint")
    req=Request(url+"?"+urlencode(params),headers={"APCA-API-KEY-ID":key,"APCA-API-SECRET-KEY":secret,"Accept":"application/json"})
    try:
        with build_opener(NoRedirect).open(req,timeout=8) as response:raw=response.read(2_000_001)
    except HTTPError as e:raise RuntimeError(f"Market data HTTP {e.code}; no feed fallback") from None
    available=now()
    if len(raw)>2_000_000:raise ValueError("Response too large")
    return receipt(kind,start,available,json.loads(raw))

def check(r,kind,target):
    if r["kind"]!=kind or r["source"]!="alpaca_sip" or contract.digest({k:v for k,v in r.items() if k!="sha256"})!=r["sha256"]:
        raise ValueError("Receipt integrity mismatch")
    requested,available=time(r["requested_at"]),time(r["available_at"])
    if not target-timedelta(seconds=20)<=requested<=available<=target:return False
    return True

def quote(r,symbol,target):
    if not check(r,"quotes",target):return {"status":"missing"}
    q=r["body"].get("quotes",{}).get(symbol)
    if not q:return {"status":"missing"}
    out=dict(status="valid",event_at=q["t"],available_at=r["available_at"],
             bid=str(q["bp"]),ask=str(q["ap"]),bid_size=str(q["bs"]),ask_size=str(q["as"]),source_sha256=r["sha256"])
    try:contract.quote(out,target)
    except (ValueError,ArithmeticError):return {"status":"missing"}
    return out

def bars(r,symbol,target):
    if not check(r,"bars",target) or r["body"].get("next_page_token"):return {}
    local=target.astimezone(NY)
    start=local.replace(hour=9,minute=30)
    last=target-timedelta(minutes=2)
    out={}
    for b in r["body"].get("bars",{}).get(symbol,[]):
        t=time(b["t"])
        if t<start or t>last or t.second or t.microsecond or t in out:return {}
        o,h,l,c,v=map(number,(b["o"],b["h"],b["l"],b["c"],b["v"]))
        if not 0<l<=min(o,c)<=max(o,c)<=h or v<0:return {}
        out[t]=(h,l,c,v)
    return out

def mark(r,event,target,value,source):
    # Missing feature does not assert late receipt was available at the target.
    # Use a deterministic absence marker, not a digest of a potentially late
    # response. The raw receipt remains separate.
    valid=value is not None
    return dict(event_at=stamp(event if valid else target),
                available_at=r["available_at"] if valid else stamp(target),
                status="valid" if valid else "missing",value=float(value) if valid else None,
                source=source,source_sha256=r["sha256"] if valid else contract.digest(dict(status="missing",source=source,target=stamp(target))))

def build_decisions(target,bar_receipt,quote_receipt):
    if target not in slots(target.astimezone(NY).date()):raise ValueError("Invalid slot")
    close_time=target-timedelta(minutes=2)
    allbars={s:bars(bar_receipt,s,target) for s in SYMBOLS}
    def momentum(bs,n):
        a,b=bs.get(close_time),bs.get(close_time-timedelta(minutes=n))
        return 100*(a[2]/b[2]-1) if a and b and all(close_time-timedelta(minutes=i) in bs for i in range(n+1)) else None
    bm=[momentum(allbars[s],15) for s in BENCHMARKS]
    bench=sum(bm)/len(bm) if all(x is not None for x in bm) else None
    result=[]
    for s in UNIVERSE:
        bs=allbars[s]
        window=[bs.get(target-timedelta(minutes=i)) for i in range(2,32)]
        rel=None
        if all(v is not None for v in window):
            prior=sum(v[3] for v in window[15:])
            if prior>0:rel=sum(v[3] for v in window[:15])/prior
        pos=None
        local=target.astimezone(NY);day_start=local.replace(hour=9,minute=30)
        expected=int((close_time-day_start).total_seconds()/60)+1
        if close_time in bs and len(bs)==expected:
            hi=max(v[0] for v in bs.values());lo=min(v[1] for v in bs.values())
            pos=(bs[close_time][2]-lo)/(hi-lo) if hi>lo else Decimal(".5")
        vals={"momentum_5m_pct":momentum(bs,5),"momentum_15m_pct":momentum(bs,15),
              "relative_volume":rel,"range_position":pos,"benchmark_momentum_pct":bench}
        f={k:mark(bar_receipt,close_time+timedelta(minutes=1),target,v,"alpaca_sip_completed_bars") for k,v in vals.items()}
        q=quote(quote_receipt,s,target)
        spread=imb=None;event=target
        if q["status"]=="valid":
            b,a,bsz,asz=map(number,(q["bid"],q["ask"],q["bid_size"],q["ask_size"]))
            spread=100*(a-b)/((a+b)/2);imb=(bsz-asz)/(bsz+asz);event=time(q["event_at"])
        f["spread_pct"]=mark(quote_receipt,event,target,spread,"alpaca_sip_latest_quote")
        f["displayed_size_imbalance"]=mark(quote_receipt,event,target,imb,"alpaca_sip_latest_quote")
        rec=dict(manifest_sha256=contract.digest(MANIFEST),decision_at=stamp(target),symbol=s,stream="research_only",features=f)
        ident=contract.decision(MANIFEST,rec)
        result.append(dict(decision_sha256=ident,record=rec))
    return result

def build_labels(target,decisions,entry_receipt,exit_receipt,label_at):
    a,z=target+timedelta(minutes=1),target+timedelta(minutes=31)
    if sorted(d["record"]["symbol"] for d in decisions)!=UNIVERSE:
        raise ValueError("Incomplete or duplicate decision set")
    out=[]
    for d in decisions:
        rec=d["record"];s=rec["symbol"]
        o=dict(decision_sha256=d["decision_sha256"],symbol=s,label_at=stamp(label_at),
               entry_target=stamp(a),exit_target=stamp(z),entry=quote(entry_receipt,s,a),exit=quote(exit_receipt,s,z))
        out.append(dict(outcome=o,verification=contract.label(MANIFEST,rec,o)))
    return out

def save_once(path,obj):
    # Exclusive immutable files, never overwrite a prior receipt/decision.
    payload=json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)
    with path.open("x") as f:
        f.write(payload+"\n");f.flush();os.fsync(f.fileno())

def wait_until(at):
    while (left:=(at-now()).total_seconds())>0:wall.sleep(min(left,30))

def run_day(day,folder):
    targets=slots(day)
    if now()<contract.START or now().astimezone(NY).date()!=day:raise RuntimeError("Only current prospective session permitted")
    os.umask(0o077)
    folder=Path(folder)/day.isoformat()
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    plan=dict(manifest=MANIFEST,protocol=PROTOCOL,features=FEATURE_SPEC,calendar=CALENDAR)
    p=folder/"plan.json"
    if p.exists():
        if json.loads(p.read_text())!=plan:raise ValueError("Manifest changed")
    else:save_once(p,plan)
    for t in targets:
        slot=folder/t.astimezone(NY).strftime("%H%M")
        if slot.exists():continue  # existing partial evidence is never repaired retrospectively
        slot.mkdir(mode=0o700)
        if now()>t-timedelta(seconds=15):
            save_once(slot/"missed.json",dict(target=stamp(t),observed_at=stamp(now()),reason="late_start"));continue
        wait_until(t-timedelta(seconds=15))
        b=download("bars",t);save_once(slot/"bars.json",b)
        wait_until(t-timedelta(seconds=3))
        if now()>=t:
            save_once(slot/"missed.json",dict(target=stamp(t),observed_at=stamp(now()),reason="late_bars"));continue
        q=download("quotes",t);save_once(slot/"pre_quote.json",q)
        wait_until(t)
        decisions=build_decisions(t,b,q)
        if now()>=t+timedelta(seconds=50):
            save_once(slot/"missed.json",dict(target=stamp(t),observed_at=stamp(now()),reason="late_decision"));continue
        save_once(slot/"decisions.json",dict(persist_started_at=stamp(now()),decisions=decisions))
        a,z=t+timedelta(minutes=1),t+timedelta(minutes=31)
        committed=now()
        if committed>=a-timedelta(seconds=3):
            save_once(slot/"missed.json",dict(target=stamp(t),observed_at=stamp(committed),reason="late_decision_commit"));continue
        save_once(slot/"decision_commit.json",dict(committed_at=stamp(committed),decisions_sha256=contract.digest(decisions)))
        wait_until(a-timedelta(seconds=3))
        entry=download("quotes",a);save_once(slot/"entry_quote.json",entry)
        wait_until(z-timedelta(seconds=3))
        exit=download("quotes",z);save_once(slot/"exit_quote.json",exit)
        wait_until(z+timedelta(seconds=1))
        save_once(slot/"labels.json",build_labels(t,decisions,entry,exit,now()))
        print(f"Recorded {day} {t.astimezone(NY):%H:%M}: {len(decisions)} references; no orders",flush=True)

def audit_folder(folder,asof):
    """Replay complete receipts from disk, count absent/partial slots explicitly.
    No model fitting or source authenticity claim. The supplied asof is a
    reporting cutoff, never a way to fetch or backfill a missed slot.
    """
    folder=Path(folder); counts=dict(planned=0,future=0,complete=0,missing=0,partial=0,
                                  decisions=0,complete_features=0,resolved_quotes=0)
    for day in MANIFEST["sessions"]:
        for t in slots(date.fromisoformat(day)):
            counts["planned"]+=1
            slot=folder/day/t.astimezone(NY).strftime("%H%M")
            if asof<=t+timedelta(minutes=31):
                counts["future"]+=1;continue
            if not slot.exists():
                counts["missing"]+=1;continue
            required=("bars","pre_quote","decisions","decision_commit","entry_quote","exit_quote","labels")
            if not all((slot/(k+".json")).exists() for k in required):
                counts["partial"]+=1;continue
            d={k:json.loads((slot/(k+".json")).read_text()) for k in required}
            plan=json.loads((folder/day/"plan.json").read_text())
            if plan!=dict(manifest=MANIFEST,protocol=PROTOCOL,features=FEATURE_SPEC,calendar=CALENDAR):
                raise ValueError("Plan mismatch")
            rebuilt=build_decisions(t,d["bars"],d["pre_quote"])
            if d["decisions"]["decisions"]!=rebuilt or d["decision_commit"]["decisions_sha256"]!=contract.digest(rebuilt):
                raise ValueError("Decision replay mismatch")
            if not t<=time(d["decisions"]["persist_started_at"])<=time(d["decision_commit"]["committed_at"])<t+timedelta(minutes=1):
                raise ValueError("Decision commit chronology mismatch")
            labels=d["labels"]
            if not labels:raise ValueError("Empty label set")
            at=time(labels[0]["outcome"]["label_at"])
            if at>asof or build_labels(t,rebuilt,d["entry_quote"],d["exit_quote"],at)!=labels:
                raise ValueError("Label replay mismatch")
            counts["complete"]+=1;counts["decisions"]+=len(rebuilt)
            counts["complete_features"]+=sum(x["verification"]["feature_complete"] for x in labels)
            counts["resolved_quotes"]+=sum(x["verification"]["quote_return_pct"] is not None for x in labels)
    return dict(counts,manifest_sha256=contract.digest(MANIFEST),promotion_eligible=False,
                actual_fills=False,actual_costs=False,holdout_accessed=False)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--check-plan",action="store_true");p.add_argument("--day");p.add_argument("--audit",action="store_true");p.add_argument("--output",default="/tmp/supreme-v19-prospective")
    a=p.parse_args()
    if a.check_plan:print(json.dumps(dict(manifest_sha256=contract.digest(MANIFEST),sessions=len(MANIFEST["sessions"]),planned_decisions=len(MANIFEST["sessions"])*len(HOURS)*len(UNIVERSE),max_requests_per_day=20,promotion_eligible=False)))
    elif a.audit:print(json.dumps(audit_folder(a.output,now())))
    elif a.day:run_day(date.fromisoformat(a.day),a.output)
    else:p.error("Supply --check-plan, --audit or --day; no implicit execution")
