import unittest
from datetime import datetime, timezone, timedelta
from backend.v20_market_intelligence import MarketRadar, score_snapshot, eligible_assets

NOW = datetime(2026,12,28,15,0,tzinfo=timezone.utc)

def snap(ts=NOW):
    return {'latestQuote':{'bp':41.45,'ap':41.46,'t':ts.isoformat()},
            'latestTrade':{'p':41.46,'t':ts.isoformat()}, 'minuteBar':{'o':41.4,'c':41.46,'t':ts.isoformat()},
            'dailyBar':{'v':200000,'vw':41.2,'h':41.7,'l':40,'t':'2026-12-28T05:00:00+00:00'},
            'prevDailyBar':{'v':900000,'c':40.5}}

def asset(sym, exchange='NYSE', tradable=True):
    return {'symbol':sym,'name':sym,'exchange':exchange,'tradable':tradable,'status':'active','class':'us_equity'}

class RadarTests(unittest.TestCase):
    def test_mp_qualifies_as_research(self):
        row=score_snapshot('MP',snap(),NOW)
        self.assertEqual(row['entryStatus'],'RESEARCH_ONLY')
        self.assertGreater(row['score'],0)
    def test_stale_future_and_invalid_spread_fail(self):
        for ts in [NOW-timedelta(minutes=8),NOW+timedelta(seconds=5)]:
            self.assertIsNone(score_snapshot('MP',snap(ts),NOW))
        bad=snap(); bad['latestQuote']['ap']=43
        self.assertIsNone(score_snapshot('MP',bad,NOW))
        bad=snap(); bad['latestQuote']['bp']=0
        self.assertIsNone(score_snapshot('MP',bad,NOW))
        bad=snap(); bad['dailyBar']['t']='2026-12-24T05:00:00+00:00'
        self.assertIsNone(score_snapshot('MP',bad,NOW))
    def test_no_otc_or_nontradable(self):
        self.assertEqual(eligible_assets([asset('MP'),asset('OTC','OTC'),asset('BAD',tradable=False)]),[('MP','MP')])
    def test_nontechnology_discovery_with_news_and_no_orders(self):
        paths=[]
        def fetch(url,params):
            paths.append(url)
            if url.endswith('/clock'): return {'is_open':True}
            if url.endswith('/assets'): return [asset('MP'),asset('FANG'),asset('NOT','OTC')]
            if url.endswith('/movers'): return {'last_updated':NOW.isoformat(),'gainers':[{'symbol':'MP'}]}
            if url.endswith('/most-actives'): return {'last_updated':NOW.isoformat(),'most_actives':[{'symbol':'FANG'}]}
            if url.endswith('/snapshots'): return {'MP':snap(),'FANG':snap()}
            if url.endswith('/news'): return {'news':[{'headline':'Related article','source':'test','symbols':['MP'],'created_at':NOW.isoformat()}]}
            raise AssertionError(url)
        radar=MarketRadar('','',False,fetch,lambda:NOW)
        radar.run_once(); result=radar.snapshot()
        self.assertTrue(result['readOnly']); self.assertFalse(result['automaticEntryEnabled']);self.assertEqual(result['snapshotCount'],2)
        self.assertEqual({r['symbol'] for r in result['rows']},{'MP','FANG'})
        self.assertEqual(next(r for r in result['rows'] if r['symbol']=='MP')['news'][0]['headline'],'Related article')
        self.assertTrue(all('/orders' not in p for p in paths))
    def test_missing_screeners_fallback_and_missing_snapshots(self):
        def fetch(url,params):
            if url.endswith('/clock'): return {'is_open':True}
            if url.endswith('/assets'): return [asset('MP'),asset('FANG')]
            if url.endswith('/snapshots'): return {'snapshots':{'MP':snap()}}
            if url.endswith('/news'): return {'news':[]}
            raise RuntimeError('provider down')
        r=MarketRadar('','',False,fetch,lambda:NOW);r.run_once();result=r.snapshot()
        self.assertEqual(result['snapshotCount'],1);self.assertEqual(result['lastCompletedSweepSnapshots'],1)
        self.assertEqual(result['rows'][0]['symbol'],'MP');self.assertEqual(len(result['errors']),2)
    def test_closed_market_and_expiration(self):
        r=MarketRadar('','',False,lambda u,p:{'is_open':False},lambda:NOW);r.run_once()
        self.assertEqual(r.snapshot()['status'],'market_closed')
        r.result={'status':'ready','rows':[score_snapshot('MP',snap(),NOW)]}
        r.now=lambda:NOW+timedelta(minutes=9)
        self.assertEqual(r.snapshot()['status'],'expired');self.assertFalse(r.snapshot()['rows'])

if __name__=='__main__': unittest.main()
