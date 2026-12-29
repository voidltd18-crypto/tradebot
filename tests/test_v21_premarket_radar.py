"""Pre-market ranking is indicative only; opening re-scans fail closed."""
import unittest
from datetime import datetime, timezone, timedelta
from backend.v20_market_intelligence import MarketRadar, score_premarket, score_snapshot
from backend.v20_entry_admission import discoverable_symbols

UTC = timezone.utc
NOW = datetime(2026,12,29,14,0,tzinfo=UTC)
OPEN = NOW+timedelta(minutes=30)
DAY = '2026-12-28'

def sample(ts=NOW-timedelta(minutes=15), prior=DAY):
    return {'latestQuote':{'bp':31.49,'ap':31.51,'t':ts.isoformat()},
            'latestTrade':{'p':31.5,'t':ts.isoformat()},
            'minuteBar':{'o':31.4,'c':31.5,'v':4000,'t':ts.isoformat()},
            'dailyBar':{'c':29.57,'t':prior+'T05:00:00Z'},
            'prevDailyBar':{'c':30,'t':'2026-12-24T05:00:00Z'}}

def asset(symbol):
    return {'symbol':symbol,'name':symbol+' Common Stock','exchange':'NYSE',
            'tradable':True,'fractionable':True,'status':'active','class':'us_equity'}

def admit(result, now):
    return discoverable_symbols(result,configured_symbols={'AMD'},excluded_symbols={'AMD'},enabled=True,now=now)

class PremarketTests(unittest.TestCase):
    def test_premarket_uses_verified_prior_close_when_daily_bar_is_previous_day(self):
        r=score_premarket('IONQ',sample(),NOW,DAY,'IonQ Common Stock')
        self.assertEqual(r['session'],'premarket')
        self.assertEqual(r['entryStatus'],'RESEARCH_ONLY')
        self.assertEqual(r['dataDelaySeconds'],900)
        self.assertAlmostEqual(r['changePct'],6.53,places=2)
        self.assertEqual(r['minuteVolume'],4000)
        self.assertNotIn('volumePaceVsPreviousDay',r)
        s=sample();s['prevDailyBar']=s['dailyBar'];s['dailyBar']={'t':'2026-12-29T05:00:00Z','c':32}
        self.assertEqual(score_premarket('IONQ',s,NOW,DAY)['changePct'],r['changePct'])
    def test_stale_future_prior_session_wide_spread_and_low_activity_rejected(self):
        for ts in [NOW,NOW-timedelta(minutes=25),NOW-timedelta(days=1)]:
            self.assertIsNone(score_premarket('IONQ',sample(ts),NOW,DAY))
        self.assertIsNone(score_premarket('IONQ',sample(prior='2026-12-24'),NOW,DAY))
        for k,field,val in [('latestQuote','ap',35),('minuteBar','v',1),('latestTrade','p',3)]:
            s=sample();s[k][field]=val
            self.assertIsNone(score_premarket('IONQ',s,NOW,DAY))
    def test_pre_market_iex_also_never_admitted(self):
        r=score_premarket('IONQ',sample(NOW),NOW,DAY,'IonQ Common Stock',feed='iex')
        r['brokerFractionable']=True
        for status in ['premarket_ready','ready']:
            result={'status':status,'session':'premarket','updatedAt':NOW.isoformat(),'rows':[r]}
            self.assertEqual(admit(result,NOW),())
        self.assertEqual(admit({'status':'ready','updatedAt':NOW.isoformat(),'rows':[r]},NOW),())
    def test_opening_revalidation_and_news_seed(self):
        t=[NOW]; calls=[]
        def fetch(url,params):
            calls.append((url,params))
            if url.endswith('/clock'):
                return {'is_open':t[0]>=OPEN,'next_open':OPEN.isoformat(),'timestamp':t[0].isoformat()}
            if url.endswith('/calendar'):
                return [{'date':DAY},{'date':'2026-12-29'}]
            if url.endswith('/assets'): return [asset('IONQ'),asset('MP')]
            if url.endswith('/movers'): return {'last_updated':t[0].isoformat(),'gainers':[]}
            if url.endswith('/most-actives'): return {'last_updated':t[0].isoformat(),'most_actives':[]}
            if url.endswith('/news'):
                return {'news':[{'symbols':['IONQ'],'headline':'Index inclusion','created_at':NOW.isoformat()}]}
            if url.endswith('/snapshots'):
                if t[0]<OPEN:
                    self.assertEqual(params['feed'],'delayed_sip')
                    return {'IONQ':sample(t[0]-timedelta(minutes=15))}
                self.assertEqual(params['feed'],'iex')
                s=sample(t[0]);s['dailyBar']={'t':'2026-12-29T05:00:00Z','v':100000,'vw':31.4,'h':32,'l':31}
                s['prevDailyBar']={'c':29.57,'v':4000000}
                return {'IONQ':s,'MP':{}}
            raise AssertionError(url)
        radar=MarketRadar('','',False,fetch,lambda:t[0]);radar.run_once()
        r=radar.snapshot()
        self.assertEqual(r['status'],'premarket_ready')
        self.assertIn('overnight-news',r['rows'][0]['sources'])
        self.assertEqual(r['rows'][0]['news'][0]['headline'],'Index inclusion')
        self.assertEqual(admit(r,t[0]),())
        t[0]=OPEN
        self.assertEqual(radar.snapshot()['status'],'waiting_regular')
        self.assertEqual(radar.snapshot()['rows'],[])
        t[0]=OPEN+timedelta(minutes=2);radar.run_once()
        r=radar.snapshot();self.assertEqual(r['status'],'ready')
        self.assertEqual(r['rows'][0]['feed'],'iex')
        self.assertIn('premarket-watch',r['rows'][0]['sources'])
        self.assertEqual(admit(r,t[0]),('IONQ',))
        self.assertTrue(all('/orders' not in url for url,params in calls))
    def test_regular_rejects_pre_open_observation(self):
        s=sample(OPEN-timedelta(seconds=30));s['dailyBar']={'t':'2026-12-29T05:00:00Z','v':100000,'vw':31.4,'h':32,'l':31}
        s['prevDailyBar']={'c':29.57,'v':4000000}
        self.assertIsNone(score_snapshot('IONQ',s,OPEN+timedelta(seconds=20)))
    def test_clock_response_timestamp_is_checked_after_request(self):
        current=[NOW]
        def fetch(url,params):
            if url.endswith('/clock'):
                current[0]+=timedelta(seconds=1)
                return {'is_open':False,'next_open':OPEN.isoformat(),'timestamp':current[0].isoformat()}
            if url.endswith('/calendar'):
                return []
            raise AssertionError(url)
        radar=MarketRadar('','',False,fetch,lambda:current[0]);radar.run_once()
        self.assertEqual(radar.snapshot()['status'],'premarket_unverified')
        self.assertIn('No verified previous trading session',radar.snapshot()['errors'])
    def test_nontrading_day_fails_closed(self):
        def fetch(url,params):
            self.assertTrue(url.endswith('/clock'))
            return {'is_open':False,'next_open':(OPEN+timedelta(days=1)).isoformat(),'timestamp':NOW.isoformat()}
        radar=MarketRadar('','',False,fetch,lambda:NOW);radar.run_once()
        self.assertEqual(radar.snapshot()['status'],'market_closed')
    def test_session_calendar_missing_fails_closed(self):
        def fetch(url,params):
            if url.endswith('/clock'):
                return {'is_open':False,'next_open':OPEN.isoformat(),'timestamp':NOW.isoformat()}
            if url.endswith('/calendar'): return []
            raise AssertionError(url)
        radar=MarketRadar('','',False,fetch,lambda:NOW);radar.run_once()
        self.assertEqual(radar.snapshot()['status'],'premarket_unverified')
        self.assertFalse(radar.snapshot()['rows'])

if __name__ == '__main__': unittest.main()
