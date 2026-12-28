"""V20 advisory-only broad US market radar. No order or portfolio mutations.

Discover across exchange-listed tradable equities using Alpaca screeners and a
bounded rotating inventory. IEX snapshots are explicitly labelled; the rank is
an uncalibrated heuristic, not a buy signal or a probability of profit.
"""
from datetime import datetime, timezone, timedelta
import json
import math
import re
import threading
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

UTC = timezone.utc
NY = ZoneInfo('America/New_York')
INTERVAL = 300
MAX_QUOTE_AGE = 120
BATCH = 100
ROTATING_COUNT = 500
MAX_RANKED = 10
DATA = 'https://data.alpaca.markets'
EXCHANGES = {'NYSE', 'NASDAQ', 'AMEX', 'ARCA', 'BATS', 'NYSEARCA'}


def stamp(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return parsed if parsed.tzinfo else None
    except (ValueError, TypeError):
        return None


def fresh(value, now, seconds=MAX_QUOTE_AGE):
    dt = stamp(value)
    return dt is not None and 0 <= (now - dt).total_seconds() <= seconds


def number(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else 0.0
    except (TypeError, ValueError):
        return 0.0


def eligible_assets(assets):
    return sorted({a['symbol']: str(a.get('name') or a['symbol'])[:120] for a in assets
            if isinstance(a, dict) and a.get('tradable') is True
            and a.get('status') == 'active' and a.get('class', a.get('asset_class')) == 'us_equity'
            and str(a.get('exchange') or '').upper() in EXCHANGES
            and re.fullmatch(r'[A-Z]{1,5}(?:[.-][A-Z])?', str(a.get('symbol') or ''))}.items())


def score_snapshot(symbol, snap, now, name='', sources=()):
    if not isinstance(snap, dict):
        return None
    quote, trade = snap.get('latestQuote') or {}, snap.get('latestTrade') or {}
    day, prev, minute = snap.get('dailyBar') or {}, snap.get('prevDailyBar') or {}, snap.get('minuteBar') or {}
    if not (fresh(quote.get('t'), now) and fresh(trade.get('t'), now) and fresh(minute.get('t'), now, 180)):
        return None
    current_session = now.astimezone(NY).date()
    day_ts = stamp(day.get('t'))
    if not day_ts or day_ts.astimezone(NY).date() != current_session:
        return None
    bid, ask, price = number(quote.get('bp')), number(quote.get('ap')), number(trade.get('p'))
    close, vwap, high, low = (number(prev.get('c')), number(day.get('vw')), number(day.get('h')), number(day.get('l')))
    volume, prev_volume = number(day.get('v')), number(prev.get('v'))
    if not (5 <= price <= 800 and 0 < bid <= ask and close > 0 and vwap > 0 and high >= low > 0 and prev_volume > 0):
        return None
    spread = (ask-bid)/((ask+bid)/2)*100
    change = (price/close-1)*100
    above = (price/vwap-1)*100
    minute_open, minute_close = number(minute.get('o')), number(minute.get('c'))
    if minute_open <= 0 or minute_close <= 0:
        return None
    minute_change = (minute_close/minute_open-1)*100
    elapsed = max(5, min(390, (now.astimezone(NY).hour*60+now.astimezone(NY).minute)-570))
    pace = volume / (prev_volume * elapsed/390)
    # Do not confuse an extreme daily gain with a reasonable entry; stringent
    # freshness and liquidity checks are research filters, not live order gates.
    if spread > .35 or not .3 <= change <= 12 or not 0 <= above <= 3 or minute_change < -.3 or volume*price < 250000 or pace < .7:
        return None
    score = (min(change, 6)*4 + min(pace, 5)*5 + min(above, 1.5)*8
             + min(12, math.log10(max(1, volume*price))) - spread*20
             - max(0, change-6)*3 - max(0, above-1.5)*5)
    return {'symbol':symbol, 'name':name, 'score':round(score,2), 'price':round(price,4),
            'changePct':round(change,2), 'spreadPct':round(spread,3), 'vwapDistancePct':round(above,2),
            'volume':int(volume), 'volumePaceVsPreviousDay':round(pace,2), 'quoteTimestamp':quote['t'],
            'sources':sorted(sources), 'feed':'iex', 'entryStatus':'RESEARCH_ONLY',
            'reason':f'{change:+.2f}% today; {above:.2f}% above VWAP; {pace:.1f}x prior-day volume pace; {spread:.2f}% spread'}


class MarketRadar:
    def __init__(self, key, secret, paper, getter=None, now=None):
        self.headers = {'APCA-API-KEY-ID':key, 'APCA-API-SECRET-KEY':secret}
        self.broker = 'https://paper-api.alpaca.markets' if paper else 'https://api.alpaca.markets'
        self.get = getter or self._get
        self.now = now or (lambda: datetime.now(UTC))
        self.assets = {}
        self.fractionable = set()
        self.assets_at = None
        self.cursor = 0
        self.sweep = 0
        self.last_rows = []
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = None
        self.result = {'version':'V20', 'status':'warming', 'rows':[], 'readOnly':True,
                       'automaticEntryEnabled':False,'refreshSeconds':INTERVAL}

    def _get(self, url, params=None):
        req = Request(url + ('?' + urlencode(params) if params else ''), headers=self.headers)
        with urlopen(req, timeout=8) as response:
            # Never consume an unbounded response from an external service.
            raw = response.read(12_000_001)
            if len(raw) > 12_000_000:
                raise ValueError('response size limit')
            return json.loads(raw)

    def snapshot(self):
        with self.lock:
            result = dict(self.result)
        now = self.now()
        rows = [r for r in result.get('rows', []) if fresh(r.get('quoteTimestamp'), now, INTERVAL+MAX_QUOTE_AGE)]
        if result.get('status') == 'ready' and not rows and result.get('rows'):
            result['status'] = 'expired'
        result['rows'] = rows
        return result

    def scan(self):
        now = self.now()
        errors = []
        def read(label, url, params=None):
            try:
                return self.get(url, params)
            except Exception as e:
                # Never include headers, keys or provider bodies in logs.
                errors.append(f'{label}: {type(e).__name__} ({getattr(e,"code", "unavailable")})')
                return None
        clock = read('clock', self.broker+'/v2/clock')
        if not isinstance(clock, dict) or clock.get('is_open') is not True:
            return {'status':'market_closed' if isinstance(clock, dict) and clock.get('is_open') is False else 'unverified', 'rows':[], 'errors':errors}
        if self.assets_at is None or now-self.assets_at > timedelta(hours=12):
            data = read('assets', self.broker+'/v2/assets', {'status':'active','asset_class':'us_equity'})
            if isinstance(data,list):
                assets = dict(eligible_assets(data))
                if assets:
                    self.assets, self.assets_at = assets, now
                    self.fractionable = {a.get("symbol") for a in data if isinstance(a,dict) and a.get("fractionable") is True and a.get("symbol") in assets}
                    self.cursor = self.sweep = 0
        if not self.assets or self.assets_at is None or now-self.assets_at > timedelta(hours=24):
            return {'status':'unverified','rows':[], 'errors':errors+['No verified asset inventory']}
        symbols = list(self.assets)
        sources = {}
        def add(sym, source):
            if sym in self.assets:
                sources.setdefault(sym,set()).add(source)
        for path, key, limit in [('movers','gainers',50),('most-actives','most_actives',100)]:
            result = read(path, DATA+'/v1beta1/screener/stocks/'+path, {'top':limit})
            if isinstance(result,dict) and fresh(result.get('last_updated'),now,INTERVAL):
                for r in result.get(key,[]):
                    if isinstance(r,dict):
                        add(r.get('symbol'),path)
            elif result is not None:
                errors.append(path+': missing or stale provider timestamp')
        # Revalidate the previous shortlist instead of allowing old quotes to rank.
        for r in self.last_rows:
            add(r['symbol'],'previous-shortlist')
        rotated = symbols[self.cursor:self.cursor+ROTATING_COUNT]
        for sym in rotated:
            add(sym,'rotating-universe')
        requested, returned, covered, ranked = 0,0,0,[]
        candidates = list(sources)
        # Screen the market movers first so a large inventory cannot starve them.
        for start in range(0,len(candidates),BATCH):
            batch = candidates[start:start+BATCH]
            requested += len(batch)
            payload = read('snapshots', DATA+'/v2/stocks/snapshots',{'symbols':','.join(batch),'feed':'iex'})
            if not isinstance(payload,dict):
                continue
            data = payload.get('snapshots',payload)
            if not isinstance(data,dict):
                continue
            returned += sum(s in data for s in batch)
            covered += sum(s in data for s in batch if s in rotated)
            for sym in batch:
                row = score_snapshot(sym,data.get(sym),self.now(),self.assets[sym],sources[sym])
                if row:
                    row["brokerFractionable"] = sym in self.fractionable
                    ranked.append(row)
        # Count only snapshots actually returned; do not claim absent symbols covered.
        self.cursor += len(rotated)
        self.sweep += covered
        completed_sweep = self.sweep if self.cursor >= len(symbols) else None
        if completed_sweep is not None:
            self.cursor = self.sweep = 0
        top = sorted(ranked,key=lambda r:(-r['score'],r['symbol']))[:MAX_RANKED]
        if top:
            articles = read('news',DATA+'/v1beta1/news', {'symbols':','.join(r['symbol'] for r in top),
                'start':(now-timedelta(hours=24)).isoformat(), 'limit':50,'sort':'desc','include_content':'false'})
            news = articles.get('news',[]) if isinstance(articles,dict) else []
            for row in top:
                row['news'] = [{'headline':str(a.get('headline') or '')[:200], 'source':str(a.get('source') or '')[:60],
                                'createdAt':a.get('created_at'), 'url':str(a.get('url') or '')[:600]}
                               for a in news if isinstance(a,dict) and row['symbol'] in (a.get('symbols') or [])
                               and fresh(a.get('created_at'),self.now(),86400)][:2]
                row['newsStatus'] = 'related_headlines_only' if row['news'] else ('unavailable' if articles is None else 'none_returned')
        self.last_rows = top
        return {'status':'ready' if returned else 'unverified','rows':top,'errors':errors,
                'universeSize':len(symbols),'requestedCount':requested,'snapshotCount':returned,
                'rotationCursor':self.cursor,'rotationSnapshotsReceived':self.sweep,'lastCompletedSweepSnapshots':completed_sweep,
                'qualifiedCount':len(ranked),'feed':'iex','rankingType':'heuristic_not_backtested'}

    def run_once(self):
        try:
            result = self.scan()
        except Exception as e:
            result = {'status':'unverified','rows':[],'errors':[type(e).__name__]}
        with self.lock:
            self.result = {**result,'version':'V20','readOnly':True,'automaticEntryEnabled':False,
                           'refreshSeconds':INTERVAL,'updatedAt':self.now().isoformat()}
        print('V20 MARKET RADAR | status=%s universe=%s returned=%s qualified=%s top=%s errors=%s' % (
            result['status'],result.get('universeSize',0),result.get('snapshotCount',0),result.get('qualifiedCount',0),
            ','.join(r['symbol'] for r in result['rows']),'; '.join(result.get('errors',[]))),flush=True)

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        def work():
            while not self.stop.is_set():
                self.run_once()
                self.stop.wait(INTERVAL)
        self.thread = threading.Thread(target=work,name='v20-read-only-market-radar',daemon=True)
        self.thread.start()
