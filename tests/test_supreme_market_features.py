import unittest
from backend.supreme.market_features import summarize,vector,fit,floor_at
from datetime import timedelta
R=dict(decision_at="2026-08-03T13:30:45Z",symbol="GOOG")
def b(t,c=100):return dict(t=t.isoformat(),o=c,h=c+1,l=c-1,c=c,v=10)
class Tests(unittest.TestCase):
    def test_window_and_features(self):
        t=floor_at(R); s=summarize(R,[b(t-timedelta(minutes=i),101 if i==2 else 100) for i in range(2,17)])
        self.assertEqual(s[0],15);self.assertAlmostEqual(vector(s)[1],1)
    def test_future_and_duplicate(self):
        t=floor_at(R)
        with self.assertRaises(ValueError):summarize(R,[b(t-timedelta(minutes=1))])
        with self.assertRaises(ValueError):summarize(R,[b(t-timedelta(minutes=2))]*2)
    def test_insufficient_coverage(self):
        self.assertIsNone(vector([9,100,100,100,101,99]))
        self.assertIsNone(vector([15,None,100,100,101,99]))
    def test_refuse_holdout(self):
        with self.assertRaises(ValueError):floor_at(R|{"decision_at":"2026-09-01T13:30:00Z"})
    def test_ridge_constant(self):
        x=[1.,0.,0.,1.,0.]
        c=fit([dict(x=x,gross_return_pct=.5)]*25)
        self.assertAlmostEqual(sum(a*b for a,b in zip(x,c)),.5)
