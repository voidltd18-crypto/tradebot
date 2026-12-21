"""Read-only April–June 2026 SIP one-minute history collector.
No broker orders/account routes. Resumable daily files; private isolated import.
"""
import argparse,csv,hashlib,json,os,sys,time
from collections import Counter
from datetime import date,datetime,timedelta
from decimal import Decimal
from pathlib import Path
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.parse import urlencode
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

SYMBOLS=tuple(sorted(("GOOG","KO","MSFT","INTC","F","MARA","SAIL","CMG","NFLX","PPL","SPY","QQQ")))
START=date(2026,4,1);END=date(2026,7,1)
NY=ZoneInfo("America/New_York")
URL="https://data.alpaca.markets/v2/stocks/bars"
MAX_PAGES_PER_DAY=8
MAX_BYTES=8*1024*1024
MAX_ROWS=400000
RUN_ID="bar_evidence_apr_jun_v18"
TABLE="supreme.alpaca_bars_2026_apr_jun_v18"
FIELDS=("symbol","bar_at","open","high","low","close","volume")
REQUEST_SPEC=dict(source="alpaca_historical_refetch",feed="sip",adjustment="raw",asof="-",timeframe="1Min",start=str(START),end_exclusive=str(END),
                  symbols=list(SYMBOLS),session="09:30-15:59 America/New_York",max_pages_per_day=MAX_PAGES_PER_DAY,max_rows=MAX_ROWS,
                  actual_fills=False,actual_costs=False,holdout_accessed=False,promotion_eligible=False)
def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def days():
    d=START
    while d<END:
        if d.weekday()<5:yield d
        d+=timedelta(days=1)
def day_bounds(d):
    if not START<=d<END or d.weekday()>=5:raise ValueError("Outside development weekdays")
    return datetime(d.year,d.month,d.day,9,30,tzinfo=NY),datetime(d.year,d.month,d.day,15,59,59,999999,tzinfo=NY)
def number(n):
    v=Decimal(str(n))
    if not v.is_finite():raise ValueError("Invalid numeric bar")
    return v
def validate(symbol,row,d):
    stamp=datetime.fromisoformat(row["t"].replace("Z","+00:00"))
    if stamp.tzinfo is None:raise ValueError("Naive timestamp")
    lo,hi=day_bounds(d)
    if symbol not in SYMBOLS or not lo<=stamp<=hi or stamp.second or stamp.microsecond:raise ValueError("Unexpected bar identity/time")
    o,h,l,c,v=(number(row[k]) for k in ("o","h","l","c","v"))
    if not 0<l<=min(o,c)<=max(o,c)<=h or v<0 or v!=v.to_integral_value():raise ValueError("Invalid OHLCV")
    return (symbol,stamp.astimezone(NY).isoformat(),str(o),str(h),str(l),str(c),str(int(v)))
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise RuntimeError("Redirect refused")
def fetch(params):
    key,secret=os.environ.get("APCA_API_KEY_ID"),os.environ.get("APCA_API_SECRET_KEY")
    if not key or not secret:raise RuntimeError("Existing Alpaca credentials unavailable")
    req=Request(URL+"?"+urlencode(params),headers={"APCA-API-KEY-ID":key,"APCA-API-SECRET-KEY":secret,"Accept":"application/json"},method="GET")
    try:
        with build_opener(NoRedirect).open(req,timeout=20) as response:raw=response.read(MAX_BYTES+1)
    except HTTPError as e:raise RuntimeError(f"Market data HTTP {e.code}; completed days retained") from None
    if len(raw)>MAX_BYTES:raise RuntimeError("Response exceeded byte budget")
    return json.loads(raw)
def collect_day(d,get=fetch,sleep=time.sleep):
    a,b=day_bounds(d);params=dict(symbols=",".join(SYMBOLS),timeframe="1Min",start=a.isoformat(),end=b.isoformat(),
                                  feed="sip",adjustment="raw",asof="-",limit=10000,sort="asc")
    rows=[];seen=set();tokens=set()
    for i in range(MAX_PAGES_PER_DAY):
        reply=get(dict(params))
        bars=reply.get("bars")
        if not isinstance(bars,dict):raise ValueError("Missing bars map")
        for symbol,raw in bars.items():
            if symbol not in SYMBOLS or not isinstance(raw,list):raise ValueError("Unexpected symbol")
            for item in raw:
                row=validate(symbol,item,d);k=row[:2]
                if k in seen:raise ValueError("Duplicate bar")
                seen.add(k);rows.append(row)
        token=reply.get("next_page_token")
        if not token:break
        if not isinstance(token,str) or token in tokens:raise ValueError("Repeated/invalid page token")
        tokens.add(token);params["page_token"]=token;sleep(.4)
    else:raise RuntimeError("Incomplete pagination")
    if len(rows)>len(SYMBOLS)*390:raise ValueError("Daily row budget exceeded")
    return sorted(rows),i+1
def atomic_json(path,obj):
    t=path.with_suffix(".tmp");t.write_text(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False));t.replace(path)
def atomic_csv(path,rows):
    t=path.with_suffix(".tmp")
    with t.open("w",newline="") as f:csv.writer(f,lineterminator="\n").writerows(rows)
    t.replace(path)
def verify_day(path,meta,d):
    if hashlib.sha256(path.read_bytes()).hexdigest()!=meta["sha256"]:raise ValueError("Day digest mismatch")
    seen=set();rows=[]
    with path.open(newline="") as f:
        for r in csv.reader(f):
            if len(r)!=7:raise ValueError("Wrong CSV shape")
            s,t,o,h,l,c,v=r;row=validate(s,dict(t=t,o=o,h=h,l=l,c=c,v=v),d)
            if tuple(r)!=row or row[:2] in seen:raise ValueError("Invalid saved bar")
            seen.add(row[:2]);rows.append(row)
    if len(rows)!=meta["rows"] or rows!=sorted(rows) or dict(Counter(r[0] for r in rows))!=meta["symbols"]:raise ValueError("Day counts mismatch")
    return rows
def generate_import(folder,manifest,rows):
    sha=manifest["sha256"];n=manifest["rows"]
    js=json.dumps(manifest,separators=(",",":"),allow_nan=False).replace("'","''")
    path=folder/"import.sql";tmp=path.with_suffix(".tmp")
    with tmp.open("w") as f:
        f.write("""BEGIN;
DO $$ BEGIN IF current_database()<>'supreme_research' THEN RAISE EXCEPTION 'Wrong database'; END IF; END $$;
CREATE TABLE IF NOT EXISTS supreme.alpaca_bars_2026_apr_jun_v18(
 sha256 text NOT NULL, symbol text NOT NULL, bar_at timestamptz NOT NULL,
 open numeric NOT NULL, high numeric NOT NULL, low numeric NOT NULL, close numeric NOT NULL, volume bigint NOT NULL,
 PRIMARY KEY(sha256,symbol,bar_at),
 CHECK(bar_at >= '2026-04-01T00:00:00Z' AND bar_at < '2026-07-01T00:00:00Z'),
 CHECK(low>0 AND low<=least(open,close) AND high>=greatest(open,close) AND volume>=0)
);
CREATE TEMP TABLE stage_v18 (LIKE supreme.alpaca_bars_2026_apr_jun_v18 INCLUDING ALL) ON COMMIT DROP;
COPY stage_v18 (sha256,symbol,bar_at,open,high,low,close,volume) FROM STDIN WITH (FORMAT csv);
""")
        w=csv.writer(f,lineterminator="\n")
        for row in rows:w.writerow((sha,*row))
        f.write("\\.\n")
        f.write(f"""INSERT INTO supreme.research_results_v3(run_id,metrics,promotion_eligible) VALUES ('{RUN_ID}','{js}'::jsonb,false) ON CONFLICT(run_id) DO NOTHING;
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM supreme.research_results_v3 WHERE run_id='{RUN_ID}' AND metrics->>'sha256'='{sha}' AND NOT promotion_eligible) THEN RAISE EXCEPTION 'Different evidence already registered'; END IF;
 IF (SELECT count(*) FROM stage_v18)<>{n} THEN RAISE EXCEPTION 'Stage count mismatch'; END IF;
END $$;
INSERT INTO {TABLE} SELECT * FROM stage_v18 ON CONFLICT DO NOTHING;
DO $$ BEGIN
 IF (SELECT count(*) FROM {TABLE} WHERE sha256='{sha}')<>{n} OR EXISTS(
 SELECT 1 FROM stage_v18 s LEFT JOIN {TABLE} t USING(sha256,symbol,bar_at)
 WHERE t.symbol IS NULL OR (s.open,s.high,s.low,s.close,s.volume) IS DISTINCT FROM (t.open,t.high,t.low,t.close,t.volume)
 ) THEN RAISE EXCEPTION 'Evidence mismatch'; END IF;
END $$;
SELECT '{sha}' AS sha256,count(*) AS verified_rows,count(DISTINCT symbol) AS symbols FROM {TABLE} WHERE sha256='{sha}';
COMMIT;
""")
    tmp.replace(path)
def run(folder,get=fetch,sleep=time.sleep):
    os.umask(0o077);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    check=folder/"checkpoint.json";state=json.loads(check.read_text()) if check.exists() else dict(spec_sha256=digest(REQUEST_SPEC),days={})
    if state.get("spec_sha256")!=digest(REQUEST_SPEC) or set(state["days"])-{str(d) for d in days()}:raise ValueError("Checkpoint spec mismatch")
    all_rows=[];total_days=len(list(days()))
    for d in days():
        key=str(d);path=folder/f"{key}.csv"
        if key in state["days"]:rows=verify_day(path,state["days"][key],d)
        else:
            rows,pages=collect_day(d,get,sleep);atomic_csv(path,rows)
            state["days"][key]=dict(rows=len(rows),symbols=dict(Counter(r[0] for r in rows)),pages=pages,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            atomic_json(check,state);print(f"Completed {len(state['days'])}/{total_days} weekdays: {len(rows)} bars",flush=True);sleep(.4)
        all_rows.extend(rows)
        if len(all_rows)>MAX_ROWS:raise RuntimeError("Total row budget exceeded")
    counts=Counter(r[0] for r in all_rows)
    if not counts or counts["SPY"]==0 or counts["QQQ"]==0:raise RuntimeError("No benchmark data; no import generated")
    # Require broad monthly coverage before publishing an import; incomplete daily
    # bars are retained, not invented, and the evaluator requires exact windows.
    for month in (4,5,6):
        for symbol in SYMBOLS:
            covered=sum(meta["symbols"].get(symbol,0)>0 for day,meta in state["days"].items() if int(day[5:7])==month)
            if covered<10:raise RuntimeError("Insufficient monthly symbol coverage; no import generated")
    path=folder/"bars.csv";atomic_csv(path,all_rows)
    manifest=dict(REQUEST_SPEC,request_spec_sha256=digest(REQUEST_SPEC),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),rows=len(all_rows),
                  symbol_counts={s:counts[s] for s in SYMBOLS},days=state["days"],complete_pagination=True,independent_provider=False)
    atomic_json(folder/"manifest.json",manifest);generate_import(folder,manifest,all_rows)
    print(json.dumps(dict(sha256=manifest["sha256"],rows=len(all_rows),symbols=counts,weekdays=total_days,folder=str(folder))),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",default="/tmp/supreme-v18-history");p.add_argument("--check-plan",action="store_true");a=p.parse_args()
    if a.check_plan:print(json.dumps(dict(spec=REQUEST_SPEC,spec_sha256=digest(REQUEST_SPEC),weekdays=len(list(days())))))
    else:
        try:run(a.output)
        except Exception as e:print("Collection stopped:",type(e).__name__,str(e) if isinstance(e,RuntimeError) else "validation failure",file=sys.stderr);raise SystemExit(1) from None
