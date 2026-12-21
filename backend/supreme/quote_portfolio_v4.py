"""Fixed-slot quote-reference portfolio replay; not a live trading simulator."""
from datetime import timedelta
from .portfolio import time,number,Candidate,simulate

def replay(result,*,capital=1000,positions=5,costs=("0.00318065510962597112","0.10","0.20","0.50")):
    rules={f["name"]:tuple(map(int,f["rule"].split("_"))) for f in result["folds"]}
    def convert(rows,baseline):
        out=[]
        for r in rows:
            dt=time(r["decision_at"]); floor=dt.replace(second=0,microsecond=0)
            mo={"09":"sep","10":"oct"}[r["decision_at"][5:7]]
            start,end=(1,61) if baseline else rules[mo]
            ret=r["quote_return_pct"]
            out.append(Candidate(str(r["decision_id"]),r["symbol"],
              floor+timedelta(minutes=start),
              floor+timedelta(minutes=end) if ret is not None else None,
              number(ret) if ret is not None else None))
        return out
    return {name:{c:simulate(convert(result[key],baseline),time("2026-11-01T00:00:00Z"),
      capital=capital,positions=positions,cost_pct=c) for c in costs}
      for name,key,baseline in (("chosen","selected",False),("baseline","baseline_rows",True))}
