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
PREMARKET_DELAY = 900
PREMARKET_MAX_AGE = 300
PREMARKET_OPEN_HOUR = 4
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


def regular_session_stamp(value, now):
    ts = stamp(value)
    if ts is None:
        return False
    local = ts.astimezone(NY)
    return local.date() == now.astimezone(NY).date() and (local.hour, local.minute) >= (9, 30)


def premarket_window(clock, now):
    """Only start on a broker-confirmed trading date, before its scheduled open."""
    if not isinstance(clock, dict) or clock.get('is_open') is not False:
        return None
    opened = stamp(clock.get('next_open'))
    local = now.astimezone(NY)
    if (opened is None or stamp(clock.get('timestamp')) is None
            or not -2 <= (now-stamp(clock.get('timestamp'))).total_seconds() <= MAX_QUOTE_AGE
            or opened.astimezone(NY).date() != local.date()
            or local.hour < PREMARKET_OPEN_HOUR or now >= opened):
        return None
    return opened


def score_premarket(symbol, snap, now, previous_session, name='', sources=(), feed='delayed_sip'):
    """Separate indicative rank: only session-stamped observations and prior-session close.

    A daily bar for today may not exist before the bell. Here volume refers to the
    observed latest minute only, never inferred full-session or relative volume.
    """
    if not isinstance(snap, dict) or feed not in {'delayed_sip', 'iex'}:
        return None
    delay = PREMARKET_DELAY if feed == 'delayed_sip' else 0
    asof = now - timedelta(seconds=delay)
    local = now.astimezone(NY)
    start = local.replace(hour=PREMARKET_OPEN_HOUR, minute=0, second=0, microsecond=0)
    end = local.replace(hour=9, minute=30, second=0, microsecond=0)
    if not start <= asof < end:
        return None
    quote, trade, minute = (snap.get(k) or {} for k in ('latestQuote','latestTrade','minuteBar'))
    for item in (quote, trade, minute):
        ts = stamp(item.get('t'))
        if ts is None or not start <= ts < end or not fresh(item.get('t'), asof, PREMARKET_MAX_AGE):
            return None
    # Alpaca may return the previous trading day in dailyBar OR prevDailyBar.
    close = 0
    for key in ('dailyBar', 'prevDailyBar'):
        bar = snap.get(key) or {}
        dt = stamp(bar.get('t'))
        if dt and dt.astimezone(NY).date().isoformat() == previous_session:
            close = number(bar.get('c'))
            break
    price, bid, ask = number(trade.get('p')), number(quote.get('bp')), number(quote.get('ap'))
    vol, op, cl = (number(minute.get(k)) for k in ('v','o','c'))
    if not (5 <= price <= 800 and 0 < bid <= ask and close > 0 and op > 0 and cl > 0 and vol > 0):
        return None
    spread = (ask-bid)/((ask+bid)/2)*100
    change = (price/close-1)*100
    minute_change = (cl/op-1)*100
    turnover = vol * price
    if spread > .75 or not .3 <= change <= 12 or minute_change < -.5 or turnover < 10000:
        return None
    score = min(change,6)*4 + min(25, math.log10(turnover)*4) - spread*20 - max(0,change-6)*3
    return {'symbol':symbol,'name':name,'score':round(score,2),'price':round(price,4),
            'changePct':round(change,2),'spreadPct':round(spread,3),
            'minuteVolume':int(vol),'minuteDollarVolume':round(turnover,2),
            'quoteTimestamp':quote['t'],'sources':sorted(sources),'feed':feed,
            'dataDelaySeconds':delay,'session':'premarket','entryStatus':'RESEARCH_ONLY',
            'reason':f'{change:+.2f}% vs prior close; {int(vol):,} shares in latest observed minute; {spread:.2f}% spread'}


def score_snapshot(symbol, snap, now, name='', sources=()):
    if not isinstance(snap, dict):
        return None
    quote, trade = snap.get('latestQuote') or {}, snap.get('latestTrade') or {}
    day, prev, minute = snap.get('dailyBar') or {}, snap.get('prevDailyBar') or {}, snap.get('minuteBar') or {}
    if not (fresh(quote.get('t'), now) and fresh(trade.get('t'), now) and fresh(minute.get('t'), now, 180)):
        return None
    if not all(regular_session_stamp(item.get('t'), now) for item in (quote, trade, minute)):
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
            'sources':sorted(sources), 'feed':'iex', 'session':'regular', 'entryStatus':'RESEARCH_ONLY',
            'reason':f'{change:+.2f}% today; {above:.2f}% above VWAP; {pace:.1f}x prior-day volume pace; {spread:.2f}% spread'}


class MarketRadar:
    def __init__(self, key, secret, paper, getter=None, now=None, entry_scope=None):
        self.headers = {'APCA-API-KEY-ID':key, 'APCA-API-SECRET-KEY':secret}
        self.broker = 'https://paper-api.alpaca.markets' if paper else 'https://api.alpaca.markets'
        self.get = getter or self._get
        self.now = now or (lambda: datetime.now(UTC))
        self.entry_scope = entry_scope or (lambda: (set(), set()))
        self.assets = {}
        self.fractionable = set()
        self.assets_at = None
        self.cursor = 0
        self.sweep = 0
        self.last_rows = []
        self.last_entry_rows = []
        self.premarket_day = None
        self.previous_session = None
        self.premarket_watch_symbols = []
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
        premarket = result.get('session') == 'premarket'
        if premarket:
            next_open = stamp(result.get('nextOpen'))
            if (next_open is not None and now >= next_open) or now.astimezone(NY).hour < PREMARKET_OPEN_HOUR:
                result.update({'status':'waiting_regular','rows':[],'entryRows':[],'entryCoverageVerified':False})
                return result
        rows = [r for r in result.get('rows', []) if fresh(r.get('quoteTimestamp'), now,
            INTERVAL + (PREMARKET_MAX_AGE + r.get('dataDelaySeconds',0) if premarket else MAX_QUOTE_AGE))]
        if result.get('status') in {'ready','premarket_ready'} and not rows and result.get('rows'):
            result['status'] = 'premarket_expired' if premarket else 'expired'
        result['rows'] = rows
        entry_rows = result.get('entryRows', [])
        if any(not fresh(r.get('quoteTimestamp'), now, INTERVAL + MAX_QUOTE_AGE) for r in entry_rows):
            result.update({'entryRows':[],'entryCoverageVerified':False})
        else:
            result['entryRows'] = list(entry_rows)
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
        # Capture time after receiving the broker's response: its timestamp can
        # legitimately postdate the time just before making the request.
        now = self.now()
        next_open = premarket_window(clock, now)
        premarket = next_open is not None
        if not premarket and (not isinstance(clock, dict) or clock.get('is_open') is not True):
            local = now.astimezone(NY)
            clock_open = stamp(clock.get('next_open')) if isinstance(clock,dict) else None
            if (PREMARKET_OPEN_HOUR <= local.hour and (local.hour,local.minute) < (9,30)
                    and (clock_open is None or clock_open.astimezone(NY).date() == local.date())):
                return {'status':'premarket_unverified','session':'premarket','rows':[],
                        'nextOpen':clock_open.isoformat() if clock_open else None,
                        'errors':errors+['Pre-market clock not verified; no snapshot ranked']}
            return {'status':'market_closed' if isinstance(clock, dict) and clock.get('is_open') is False else 'unverified', 'rows':[], 'errors':errors}
        session = 'premarket' if premarket else 'regular'
        feed = 'delayed_sip' if premarket else 'iex'
        session_info = {'session':session, 'feed':feed, 'dataDelaySeconds':PREMARKET_DELAY if premarket else 0}
        if premarket:
            session_info['nextOpen'] = next_open.isoformat()
            local = now.astimezone(NY)
            day = local.date().isoformat()
            if now - timedelta(seconds=PREMARKET_DELAY) < local.replace(hour=PREMARKET_OPEN_HOUR,minute=0,second=0,microsecond=0):
                return {**session_info,'status':'premarket_waiting','rows':[],'errors':errors}
            if self.premarket_day != day or not self.previous_session:
                cal = read('calendar',self.broker+'/v2/calendar',{'start':(local.date()-timedelta(days=14)).isoformat(),'end':day})
                dates = [row.get('date') for row in cal if isinstance(row,dict) and isinstance(row.get('date'),str)
                         and re.fullmatch(r'\d{4}-\d{2}-\d{2}',row['date'])] if isinstance(cal,list) else []
                past = [d for d in dates if d < day]
                if day not in dates or not past:
                    return {**session_info,'status':'premarket_unverified','rows':[],'errors':errors+['No verified previous trading session']}
                self.premarket_day, self.previous_session = day, max(past)
                self.premarket_watch_symbols = []
        if self.assets_at is None or now-self.assets_at > timedelta(hours=12):
            data = read('assets', self.broker+'/v2/assets', {'status':'active','asset_class':'us_equity'})
            if isinstance(data,list):
                assets = dict(eligible_assets(data))
                if assets:
                    self.assets, self.assets_at = assets, now
                    self.fractionable = {a.get("symbol") for a in data if isinstance(a,dict) and a.get("fractionable") is True and a.get("symbol") in assets}
                    self.cursor = self.sweep = 0
        if not self.assets or self.assets_at is None or now-self.assets_at > timedelta(hours=24):
            return {**session_info,'status':'premarket_unverified' if premarket else 'unverified','rows':[], 'errors':errors+['No verified asset inventory']}
        symbols = list(self.assets)
        core, excluded = self.entry_scope() if not premarket else (set(), set())
        core, excluded = set(core), set(excluded)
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
        # Overnight news can identify candidates even where market screeners have
        # not published fresh results yet; headlines are not a buy signal.
        if premarket:
            articles = read('market-news',DATA+'/v1beta1/news',{'start':(now-timedelta(hours=24)).isoformat(),
                'limit':50,'sort':'desc','include_content':'false'})
            for a in (articles.get('news',[])[:50] if isinstance(articles,dict) and isinstance(articles.get('news'),list) else []):
                if isinstance(a,dict) and fresh(a.get('created_at'),now,86400):
                    for sym in (a['symbols'][:20] if isinstance(a.get('symbols'),list) else []):
                        if isinstance(sym,str) and len(sources) < 250:
                            add(sym,'overnight-news')
        # Revalidate the previous shortlist instead of allowing old quotes to rank.
        for r in self.last_rows + self.last_entry_rows:
            add(r['symbol'],'previous-shortlist')
        # Freshly re-check the early shortlist through the first half-hour of
        # the regular session, even if a prior cycle had no valid observations.
        local = now.astimezone(NY)
        if self.premarket_day == local.date().isoformat() and (premarket or (local.hour, local.minute) < (10, 0)):
            for sym in self.premarket_watch_symbols:
                add(sym,'premarket-watch')
        # Core names are sampled too, but must earn their place in exactly the
        # same prefilter and ranking as all other stocks.
        if not premarket:
            for sym in sorted(core):
                add(sym, 'configured-core')
        rotated = symbols[self.cursor:self.cursor+ROTATING_COUNT]
        for sym in rotated:
            add(sym,'rotating-universe')
        requested, returned, covered, ranked = 0,0,0,[]
        wider_returned, snapshot_failures = 0,0
        candidates = list(sources)
        # Screen the market movers first so a large inventory cannot starve them.
        for start in range(0,len(candidates),BATCH):
            batch = candidates[start:start+BATCH]
            requested += len(batch)
            payload = read('snapshots', DATA+'/v2/stocks/snapshots',{'symbols':','.join(batch),'feed':feed})
            if premarket and start == 0 and payload is None and errors and ('(403)' in errors[-1] or '(400)' in errors[-1]):
                # A rejected delayed feed never changes subscription or execution.
                # Use the existing IEX entitlement, with the reduced coverage shown.
                feed = 'iex'
                session_info.update({'feed':feed,'dataDelaySeconds':0})
                errors.append('Delayed SIP unavailable; using limited IEX pre-market coverage')
                payload = read('snapshots',DATA+'/v2/stocks/snapshots',{'symbols':','.join(batch),'feed':feed})
            if not isinstance(payload,dict):
                snapshot_failures += 1
                continue
            data = payload.get('snapshots',payload)
            if not isinstance(data,dict):
                snapshot_failures += 1
                continue
            returned += sum(s in data for s in batch)
            wider_returned += sum(s in data and s not in core for s in batch)
            covered += sum(s in data for s in batch if s in rotated)
            for sym in batch:
                row = (score_premarket(sym,data.get(sym),self.now(),self.previous_session,self.assets[sym],sources[sym],feed)
                       if premarket else score_snapshot(sym,data.get(sym),self.now(),self.assets[sym],sources[sym]))
                if row:
                    row["brokerFractionable"] = sym in self.fractionable
                    ranked.append(row)
        # Count only snapshots actually returned; do not claim absent symbols covered.
        self.cursor += len(rotated)
        self.sweep += covered
        completed_sweep = self.sweep if self.cursor >= len(symbols) else None
        if completed_sweep is not None:
            self.cursor = self.sweep = 0
        ordered = sorted(ranked,key=lambda r:(-r['score'],r['symbol']))
        top = ordered[:MAX_RANKED]
        # Filter before limiting: an ETF, non-fractionable name or excluded
        # stock must never consume the separate live-entry shortlist capacity.
        from backend.v20_entry_admission import NON_COMMON_TICKERS, ordinary_equity_name, MAX_DISCOVERY_SLOTS
        coverage_verified = (not premarket and requested > 0 and wider_returned > 0
                             and snapshot_failures == 0 and returned >= .8 * requested)
        entry_rows = [r for r in ordered if r['brokerFractionable']
                      and r['symbol'] not in NON_COMMON_TICKERS and r['symbol'] not in excluded
                      and ordinary_equity_name(r['name'])][:MAX_DISCOVERY_SLOTS] if coverage_verified else []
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
        self.last_entry_rows = entry_rows
        if premarket and top:
            self.premarket_watch_symbols = list(dict.fromkeys([r["symbol"] for r in top] + self.premarket_watch_symbols))[:20]
        if premarket and self.now() >= next_open:
            return {**session_info,'status':'waiting_regular','rows':[],'errors':errors}
        return {**session_info,'status':('premarket_ready' if returned else 'premarket_unverified') if premarket else ('ready' if returned else 'unverified'),'rows':top,'errors':errors,
                'universeSize':len(symbols),'requestedCount':requested,'snapshotCount':returned,
                'rotationCursor':self.cursor,'rotationSnapshotsReceived':self.sweep,'lastCompletedSweepSnapshots':completed_sweep,
                'qualifiedCount':len(ranked),'entryRows':entry_rows,'entryCoverageVerified':coverage_verified,
                'widerSnapshotCount':wider_returned,'entrySnapshotFailures':snapshot_failures,'rankingType':'premarket_heuristic_not_backtested' if premarket else 'heuristic_not_backtested'}

    def run_once(self):
        try:
            result = self.scan()
        except Exception as e:
            result = {'status':'unverified','rows':[],'errors':[type(e).__name__]}
        with self.lock:
            self.result = {**result,'version':'V20','readOnly':True,'automaticEntryEnabled':False,
                           'refreshSeconds':INTERVAL,'updatedAt':self.now().isoformat()}
        print('V20 MARKET RADAR | status=%s universe=%s returned=%s qualified=%s top=%s errors=%s session=%s feed=%s' % (
            result['status'],result.get('universeSize',0),result.get('snapshotCount',0),result.get('qualifiedCount',0),
            ','.join(r['symbol'] for r in result['rows']),'; '.join(result.get('errors',[])),result.get('session','closed'),result.get('feed','none')),flush=True)

        print('V22 MARKET ENTRY SHORTLIST | verified=%s requested=%s returned=%s wider=%s candidates=%s' % (
            result.get('entryCoverageVerified',False), result.get('requestedCount',0),
            result.get('snapshotCount',0),result.get('widerSnapshotCount',0),
            ','.join(r['symbol'] for r in result.get('entryRows',[])) or 'none'),flush=True)

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        def work():
            while not self.stop.is_set():
                self.run_once()
                # Revalidate after the bell rather than waiting out a full five-minute
                # pre-market interval. Never admit the pre-market result itself.
                next_open = stamp(self.result.get('nextOpen'))
                wait = INTERVAL
                if next_open is not None:
                    wait = min(wait, max(1, (next_open + timedelta(seconds=60) - self.now()).total_seconds()))
                self.stop.wait(wait)
        self.thread = threading.Thread(target=work,name='v20-read-only-market-radar',daemon=True)
        self.thread.start()
