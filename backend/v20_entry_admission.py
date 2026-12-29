"""Bounded, fail-closed discovery admission for the original Smart Portfolio.

This module cannot place an order. A radar rank only supplies a symbol to the
existing entry pipeline. It cannot alter risk sizing, order ownership or exits.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from zoneinfo import ZoneInfo

from backend.v20_market_intelligence import EXCHANGES, fresh, stamp

MAX_DISCOVERY_SLOTS = 10
MAX_RADAR_AGE_SECONDS = 360
MAX_RADAR_QUOTE_AGE_SECONDS = 420
MAX_ENTRY_QUOTE_AGE_SECONDS = 120
MAX_ENTRY_SPREAD = Decimal('0.0035')
NY = ZoneInfo('America/New_York')
# Alpaca's us_equity class also includes exchange-traded products. Avoid
# obvious funds, trusts, warrants, rights and leveraged/inverse products.
# A name screen is conservative but cannot perfectly classify every issuer.
NON_COMMON = re.compile(
    r'\b(?:ETF|ETN|ETP|FUND|TRUST|WARRANTS?|RIGHTS?|PREFERRED|PREFERENCE|NOTES?|UNITS?|'
    r'INVERSE|LEVERAGED|[234]X|SPAC|PROSHARES|DIREXION|GRANITESHARES|ULTRAPRO|'
    r'ULTRASHORT|ULTRA\s+SHORT|DAILY\s+(?:BULL|BEAR)|ISHARES|SPDR|VANECK|'
    r'VELOCITYSHARES|TRADR|DEFIANCE\s+DAILY|T-REX\s+[234]X)\b', re.I)
# Explicitly exclude commonly encountered daily-reset products even if the
# provider changes or truncates their name. This is not an exhaustive list.
NON_COMMON_TICKERS = frozenset(('SQQQ','TQQQ','SOXS','SOXL','SPXS','SPXL','UPRO','SPXU',
                                'SH','PSQ','QID','QLD','SDS','SSO','UVXY','SVXY'))



def ordinary_equity_name(name):
    return isinstance(name,str) and bool(name.strip()) and not NON_COMMON.search(name)


def discoverable_symbols(snapshot, *, configured_symbols, excluded_symbols, enabled, now=None):
    """Only fresh, explicitly broker-fractionable, ranked rows qualify.

    A missing/empty configured pool remains a hard stop (e.g. corrupt saved
    settings). Excluded core names cannot be reintroduced by the radar.
    """
    now = now or datetime.now(timezone.utc)
    if not enabled or not configured_symbols or not isinstance(snapshot,dict):
        return ()
    if snapshot.get('session') == 'premarket' or snapshot.get('status') != 'ready' or not fresh(snapshot.get('updatedAt'),now,MAX_RADAR_AGE_SECONDS):
        return ()
    updated = stamp(snapshot.get('updatedAt'))
    if updated.astimezone(NY).date() != now.astimezone(NY).date():
        return ()
    # The execution shortlist is ranked after instrument filtering, independently
    # of the advisory top ten. Never promote an advisory-only row.
    rows = snapshot.get('entryRows') if snapshot.get('entryCoverageVerified') is True else None
    if not isinstance(rows,list):
        return ()
    admitted = []
    for row in rows[:MAX_DISCOVERY_SLOTS]:
        if not isinstance(row,dict):
            continue
        sym = row.get('symbol')
        if not isinstance(sym,str) or not re.fullmatch(r'[A-Z]{1,5}(?:[.-][A-Z])?',sym):
            continue
        if sym in NON_COMMON_TICKERS or sym in excluded_symbols or sym in admitted or row.get('brokerFractionable') is not True:
            continue
        if row.get('session') == 'premarket' or row.get('feed') != 'iex' or not ordinary_equity_name(row.get('name')):
            continue
        if not fresh(row.get('quoteTimestamp'),now,MAX_RADAR_QUOTE_AGE_SECONDS):
            continue
        quote_time = stamp(row.get('quoteTimestamp'))
        if quote_time.astimezone(NY).date() != now.astimezone(NY).date():
            continue
        admitted.append(sym)
        if len(admitted) >= MAX_DISCOVERY_SLOTS:
            break
    return tuple(admitted)


def market_entry_batch(snapshot, *, configured_symbols, excluded_symbols, enabled, now=None):
    """Return the single, sector-neutral shortlist and generation, or None.

    Core symbols get no reserved slots. Empty/invalid coverage cannot silently
    fall back to a core-only buy. Excluded core names remain excluded.
    """
    if not isinstance(snapshot, dict) or snapshot.get('entryCoverageVerified') is not True:
        return None
    now = now or datetime.now(timezone.utc)
    if (not enabled or not configured_symbols or snapshot.get('session') != 'regular'
            or snapshot.get('status') != 'ready'
            or not fresh(snapshot.get('updatedAt'), now, MAX_RADAR_AGE_SECONDS)):
        return None
    if not isinstance(snapshot.get('entryRows'), list):
        return None
    symbols = discoverable_symbols(snapshot, configured_symbols=configured_symbols,
        excluded_symbols=excluded_symbols, enabled=enabled, now=now)
    # Any changed, stale or corrupt row invalidates the comparison instead of
    # accidentally promoting the remaining subset (possibly core-only).
    if len(symbols) != len(snapshot['entryRows']):
        return None
    return (snapshot['updatedAt'], symbols)


def verify_discovery_asset(asset):
    exchange = getattr(asset.exchange, 'value', asset.exchange)
    if getattr(asset, 'symbol', None) in NON_COMMON_TICKERS or str(exchange).upper() not in EXCHANGES or not ordinary_equity_name(getattr(asset,'name',None)):
        raise ValueError('BUY BLOCKED | V20 asset type or listing not verified')


def verify_discovery_quote(quote, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        bid, ask = Decimal(str(quote['bid'])), Decimal(str(quote['ask']))
        if not bid.is_finite() or not ask.is_finite() or not 0 < bid <= ask:
            raise ValueError('invalid quote')
        spread = (ask-bid)/((ask+bid)/2)
        if not fresh(quote.get('timestamp'),now,MAX_ENTRY_QUOTE_AGE_SECONDS) or spread > MAX_ENTRY_SPREAD:
            raise ValueError('stale or wide quote')
    except (KeyError,TypeError,ValueError,InvalidOperation):
        raise ValueError('BUY BLOCKED | V20 requires a fresh quote and spread at most 0.35%') from None


def verify_no_daily_discovery_fill(broker, symbol, now=None):
    """Protect today's manual and automated cycles, even before DB fill sync.

    Any same-session fill (buy OR sell) blocks a new dynamic entry. Missing,
    malformed or truncated order history blocks rather than guessing.
    """
    now = now or datetime.now(timezone.utc)
    start = now.astimezone(NY).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc)
    try:
        params = {'activity_types':'FILL','after':start.isoformat(),'direction':'asc','page_size':100}
        seen_tokens = set()
        for _ in range(10):
            rows = broker.get('/account/activities',data=dict(params))
            if not isinstance(rows,list) or len(rows)>100:
                raise ValueError('invalid history')
            for row in rows:
                if not isinstance(row,dict) or not row.get('id') or not row.get('symbol') or row.get('activity_type') != 'FILL' or row.get('side') not in {'buy','sell'}:
                    raise ValueError('invalid fill')
                qty = Decimal(str(row['qty']))
                at = stamp(row.get('transaction_time'))
                if not qty.is_finite() or qty<=0 or at is None or not start<=at<=now:
                    raise ValueError('invalid fill quantity or time')
                if row['symbol']==symbol:
                    return _daily_fill_block()
            if len(rows)<100:
                return
            token = rows[-1]['id']
            if token in seen_tokens:
                raise ValueError('pagination stalled')
            seen_tokens.add(token)
            params['page_token'] = token
        raise ValueError('pagination limit')
    except DailyFillBlocked:
        raise
    except Exception:
        raise ValueError('BUY BLOCKED | V20 daily fill history unverified') from None


class DailyFillBlocked(ValueError):
    pass


def _daily_fill_block():
    raise DailyFillBlocked('BUY BLOCKED | V20 symbol already traded today (broker fill)')
