"""Research-only spaced historical cohort. No broker trading or database writes."""
import hashlib
import json
import sys
import time as wall
from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo
from .alpaca_history import fetch_page, SYMBOLS
from .market_features import floor_at, summarize, vector, fit, stats, END
from .portfolio import time, number

NY = ZoneInfo("America/New_York")
SLOTS = (600, 690, 780, 870)
COHORT_HASH = "a0d4fcbe226ae8e6f150793b81963bfa5209859b9dc9fe1782954beb65beffa8"

def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",",":"),
                                     allow_nan=False).encode()).hexdigest()

def validate_cohort(rows, *, frozen=True, end=END, universe=SYMBOLS):
    if frozen and (len(rows) != 463 or digest(rows) != COHORT_HASH):
        raise ValueError("Frozen cohort mismatch")
    ids, slots = set(), set()
    groups = defaultdict(list)
    for r in rows:
        floor = floor_at(r,end=end,universe=universe)
        ny = time(r["decision_at"]).astimezone(NY)
        slot = r["slot"]
        i = str(r["decision_id"])
        minute = ny.hour * 60 + ny.minute
        key = (r["symbol"], ny.date(), slot)
        if (type(slot) is not int or not 0 <= slot < len(SLOTS)
                or not SLOTS[slot] <= minute < SLOTS[slot]+15
                or ny.weekday() >= 5 or i in ids or key in slots
                or r["original_decision"] not in ("APPROVED","REJECTED")
                or floor+timedelta(minutes=61) >= end):
            raise ValueError("Invalid spaced candidate")
        ids.add(i); slots.add(key)
        groups[ny.date().isoformat()].append((r,floor))
    if frozen and len(groups) != 21:
        raise ValueError("Unexpected cohort dates")
    return groups

def fetch_evidence(rows, fetch=fetch_page, sleep=wall.sleep, *, frozen=True, end=END, universe=SYMBOLS):
    groups = validate_cohort(rows, frozen=frozen, end=end, universe=universe)
    summaries, prices, raw = {}, {}, []
    pages = scanned = 0
    for day, items in sorted(groups.items()):
        start = min(f-timedelta(minutes=16) for _,f in items)
        request_end = max(f+timedelta(minutes=61) for _,f in items)
        symbols = sorted({r["symbol"] for r,_ in items})
        wanted = set()
        for r,f in items:
            wanted.update((r["symbol"],f-timedelta(minutes=k)) for k in range(2,17))
            wanted.update((r["symbol"],f+timedelta(minutes=k)) for k in (1,61))
        p=dict(symbols=",".join(symbols),timeframe="1Min",start=start.isoformat(),
               end=request_end.isoformat(),feed="sip",adjustment="raw",limit=10000,sort="asc",asof="-")
        tokens, observed, found = set(), set(), {}
        while True:
            if pages >= 50: raise RuntimeError("Page budget exceeded")
            data = fetch(dict(p)); pages += 1
            if not isinstance(data.get("bars"),dict): raise ValueError("Invalid response")
            for s,bars in data["bars"].items():
                if s not in symbols: raise ValueError("Unexpected symbol")
                for b in bars:
                    scanned += 1
                    if scanned > 100000: raise RuntimeError("Row budget exceeded")
                    t = time(b["t"]); k = (s,t)
                    if not start <= t <= request_end or t.second or t.microsecond or k in observed:
                        raise ValueError("Invalid or duplicate market bar")
                    observed.add(k)
                    o,h,l,c,v = (number(b[x]) for x in ("o","h","l","c","v"))
                    if not 0 < l <= min(o,c) <= max(o,c) <= h or v < 0:
                        raise ValueError("Invalid OHLCV")
                    if k in wanted:
                        found[k] = dict(t=t.isoformat(),o=str(o),h=str(h),l=str(l),c=str(c),v=str(v))
            token=data.get("next_page_token")
            sleep(.5)
            if not token: break
            if token in tokens: raise ValueError("Repeated pagination token")
            tokens.add(token); p["page_token"]=token
        raw.extend([s,b] for (s,t),b in sorted(found.items()))
        for r,f in items:
            i,s = str(r["decision_id"]),r["symbol"]
            summaries[i] = summarize(r,[found[(s,f-timedelta(minutes=k))] for k in range(2,17)
                                        if (s,f-timedelta(minutes=k)) in found],end=end,universe=universe)
            prices[i] = [found.get((s,f+timedelta(minutes=k)),{}).get("o") for k in (1,61)]
    return dict(summaries=summaries,prices=prices,raw=raw,manifest=dict(
        source="alpaca_sip_raw_1Min",cohort_sha256=digest(rows),raw_sha256=digest(raw),
        pages=pages,input_bars=scanned,matched_points=len(raw),complete_pagination=True,
        independent_provider=False,live_availability_verified=False,promotion_eligible=False))

def rederive_rows(rows,evidence,*,frozen=True,end=END,universe=SYMBOLS):
    groups=validate_cohort(rows,frozen=frozen,end=end,universe=universe)
    ids={str(r["decision_id"]) for r in rows}
    if set(evidence["summaries"]) != ids or set(evidence["prices"]) != ids:
        raise ValueError("Incomplete or unexpected evidence keys")
    manifest=evidence["manifest"]
    if manifest.get("cohort_sha256")!=digest(rows) or manifest.get("raw_sha256")!=digest(evidence["raw"]) or manifest.get("complete_pagination") is not True:
        raise ValueError("Evidence digest mismatch")
    raw={}
    for symbol,bar in evidence["raw"]:
        k=(symbol,time(bar["t"]))
        if k in raw: raise ValueError("Duplicate evidence")
        raw[k]=bar
    consumed=set()
    out=[]
    for day,items in sorted(groups.items()):
        for r,f in items:
            i=str(r["decision_id"]); summary=evidence["summaries"][i]; x=vector(summary)
            s=r["symbol"]
            keys=[(s,f-timedelta(minutes=k)) for k in range(2,17)]
            actual=summarize(r,[raw[k] for k in keys if k in raw],end=end,universe=universe)
            if summary!=actual: raise ValueError("Feature summary mismatch")
            consumed.update(k for k in keys if k in raw)
            endpoints=[(s,f+timedelta(minutes=k)) for k in (1,61)]
            for k in endpoints:
                if k in raw:
                    bar=raw[k]
                    o,h,l,c,v=(number(bar[x]) for x in ("o","h","l","c","v"))
                    if not 0<l<=min(o,c)<=max(o,c)<=h or v<0:
                        raise ValueError("Invalid endpoint")
                    consumed.add(k)
            a,b=evidence["prices"][i]
            if [a,b]!=[raw.get(k,{}).get("o") for k in endpoints]:
                raise ValueError("Endpoint evidence mismatch")
            a,b=(number(v) if v is not None else None for v in (a,b))
            if any(v is not None and v<=0 for v in (a,b)):raise ValueError("Nonpositive price")
            y=float((b/a-1)*100) if a is not None and b is not None else None
            out.append(dict(**r,date=day,summary=summary,x=x,entry_open=str(a) if a is not None else None,
              exit_open=str(b) if b is not None else None,gross_return_pct=y))
    if set(raw)!=consumed: raise ValueError("Unexpected raw bars")
    return out

def evaluate(rows,evidence,*,frozen=True):
    out=rederive_rows(rows,evidence,frozen=frozen)
    dates=sorted({r["date"] for r in out})
    if len(dates)!=21: raise ValueError("Requires 21 chronological sessions")
    folds=[]; predictions=[]
    for a,b in ((9,15),(15,21)):
        train=[r for r in out if r["date"] in dates[:a] and r["x"] is not None and r["gross_return_pct"] is not None]
        cohort=[r for r in out if r["date"] in dates[a:b]]
        if len(train)<25:
            folds.append(dict(status="insufficient_fit",train_n=len(train),evaluation_n=len(cohort))); continue
        coef=fit(train)
        scored=[r|{"score":sum(x*w for x,w in zip(r["x"],coef))} for r in cohort if r["x"] is not None]
        predictions.extend(scored)
        folds.append(dict(train_n=len(train),first=dates[a],last=dates[b-1],evaluation_n=len(cohort),
                          coefficients=coef,scored=len(scored)))
    def report(scored):
        matched=[r for r in scored if r["gross_return_pct"] is not None]
        return dict(selected=len(scored),unresolved=len(scored)-len(matched),**stats(matched))
    for fold in folds:
        if "first" not in fold: continue
        p=[r for r in predictions if fold["first"]<=r["date"]<=fold["last"]]
        fold.update(all_available=report(p),original=report([r for r in p if r["original_decision"]=="APPROVED"]),
                    challenger=report([r for r in p if r["score"]>.2]))
    return dict(cohort_n=len(out),feature_available=sum(r["x"] is not None for r in out),
        label_available=sum(r["gross_return_pct"] is not None for r in out),
        usable=sum(r["x"] is not None and r["gross_return_pct"] is not None for r in out),
        folds=folds,pooled=dict(all_available=report(predictions),
           original=report([r for r in predictions if r["original_decision"]=="APPROVED"]),
           challenger=report([r for r in predictions if r["score"]>.2])),no_trade_return_pct=0,
        rows=out,predictions=predictions,holdout_accessed=False,actual_fills=False,
        actual_costs=False,promotion_eligible=False)

if __name__=="__main__":
    d=json.load(sys.stdin)
    if sys.argv[1:]==["fetch"]:
        print(json.dumps(fetch_evidence(d),allow_nan=False))
    elif sys.argv[1:]==["evaluate"]:
        print(json.dumps(evaluate(d["rows"],d["evidence"]),allow_nan=False))
    else: raise SystemExit("Use fetch or evaluate")
