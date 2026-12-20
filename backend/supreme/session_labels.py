"""Independent session-checkpoint verification from explicit UTC market sessions.

No inferred holiday calendar or market API calls. Supply a complete, verified
calendar independently of TradeBot. This never modifies legacy labels.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import csv

ET=ZoneInfo("America/New_York")

def parse(s):
    d=datetime.fromisoformat(s.replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("Require timezone-aware calendar")
    return d.astimezone(timezone.utc)

class Calendar:
    def __init__(self,sessions):
        self.sessions=tuple(sessions)
        if not self.sessions: raise ValueError("Empty calendar")
        for i,(a,b) in enumerate(self.sessions):
            if a.tzinfo is None or b.tzinfo is None or a>=b or (i and a<=self.sessions[i-1][1]):
                raise ValueError("Invalid or overlapping sessions")
    @classmethod
    def from_csv(cls,path):
        with open(path,newline="") as f:
            return cls([(parse(x["open_utc"]),parse(x["close_utc"])) for x in csv.DictReader(f)])
    def expected(self,observed,horizon):
        """One market hour or same local-time checkpoint 1/3/5 sessions later.
        Fail closed if calendar coverage is incomplete or target local time is
        outside a shortened session; no fabricated replacement label.
        """
        if horizon not in (1,24,72,120) or observed<self.sessions[0][0]:
            return None
        for i,(a,b) in enumerate(self.sessions):
            if observed<b:
                anchor=max(a,observed)
                break
        else: return None
        if horizon==1:
            remain=timedelta(hours=1)
            for j in range(i,len(self.sessions)):
                a,b=self.sessions[j]
                start=anchor if j==i else a
                if b-start>=remain: return start+remain
                remain-=b-start
            return None
        target=i+horizon//24
        if target>=len(self.sessions): return None
        a,b=self.sessions[target]
        local=anchor.astimezone(ET)
        due=a.astimezone(ET).replace(hour=local.hour,minute=local.minute,second=local.second,microsecond=local.microsecond).astimezone(timezone.utc)
        return due if a<=due<=b else None
    def check(self,observed,due,horizon):
        expected=self.expected(observed,horizon)
        if expected is None: return "calendar_unverified"
        return None if abs((expected-due).total_seconds())<=300 else "session_checkpoint_mismatch"
