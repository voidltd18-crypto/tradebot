"""Offline replay of verified, hashed Render compact evidence; no holdout or orders."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
from statistics import median
import json,sys
from .market_intelligence_v7 import sample,evaluate,SAMPLE_SHA
from .regime_v6 import spread
from .quote_timing_v4 import OFFSETS
from .spaced_training import digest

HASHES={
"inner0":"aeae911fbb0876bce6519ce67a2023c693c6e8f09f0660e3c1cef9a587fae3b1",
"inner1":"b6c7304043975789b9be060a581e2eec474e15a5118726cb2698cb33f94fa333",
"sep0":"883ddf156080cfe577108724855bc5799355fd9e7611a5305ab8fb27faf45e06",
"sep1":"0c3c9971894455949d8c30bb25c23c6c61672b3018fba8c3a8d45abef8679689",
"oct0":"ce34a4fc4db8e7d11a7a753ce41de20908ff6af403f3f741dc699de0612767dd",
"oct1":"6e6b02acbbf5595343138dbf4e1e7d02d0522ad8a36454c5669957a35a427738"}
CODE=dict(S="sideways",R="rising",F="falling",V="volatile",U="unknown")
QUOTE_HASH="9d200f6a80afbd41350e4eec223135aa0ff6463fc56bbede6ecd6f483b395a96"
BENCHMARK_HASH="14d6b80743ad6ce56fba3d3ff084d426eea301364dc8a1fe2daf5bc4517f0fc1"

def replay(cohort,used,compact):
    groups=sample(cohort,used);q={};contexts={}
    for name,rs in groups.items():
        for j in range(2):
            k=f"{name}{j}";txt=compact[k]
            if sha256(txt.encode()).hexdigest()!=HASHES[k]:raise ValueError("Compact evidence hash mismatch")
            lines=txt.split(";")
            if len(lines)!=20:raise ValueError("Compact sample count mismatch")
            for r,line in zip(rs[j*20:j*20+20],lines):
                i,b,sc,l,n,*pairs=line.split(",")
                if i!=str(r["decision_id"]) or i in contexts or len(pairs)!=5:raise ValueError("Sample mismatch")
                if (sc=="U")!=(int(n)<5) or b=="U":raise ValueError("Unexpected context")
                contexts[i]=dict(regime=CODE[b],scanner_regime=CODE[sc],local=CODE[l],breadth_n=int(n),benchmark_count=2)
                for o,p in zip(OFFSETS,pairs):
                    if p=="-":v=dict(status="missing")
                    else:
                        bid,ask=p.split("/");v=dict(status="valid",bid=bid,ask=ask);spread(v)
                    q[f"{i}:{o}"]=v
    if Counter(v["status"] for v in q.values())!=Counter(valid=580,missing=20):raise ValueError("Coverage mismatch")
    if Counter(x["regime"] for x in contexts.values())!=Counter(sideways=86,falling=17,rising=11,volatile=6):raise ValueError("Benchmark context mismatch")
    out=evaluate(groups,q,contexts)
    out["liquidity"]={}
    for o in (1,5):
        vals=[v for k,v in q.items() if k.endswith(":"+str(o)) and v["status"]=="valid"]
        out["liquidity"][str(o)]={"valid":len(vals),"missing":120-len(vals),
            "median_spread_pct":median(float(spread(v)) for v in vals),
            "above_015_pct":sum(float(spread(v))>.15 for v in vals)}
    out["evidence"]=dict(sample_sha256=SAMPLE_SHA,quote_sha256=QUOTE_HASH,benchmark_raw_sha256=BENCHMARK_HASH,
        compact_sha256=HASHES,valid_quotes=580,missing_quotes=20,benchmark_cases=120,benchmark_daily_requests=62,
        scanner_unknown=sum(v["scanner_regime"]=="unknown" for v in contexts.values()),
        benchmark_unknown=sum(v["regime"]=="unknown" for v in contexts.values()),original_quote_and_bar_validation_on_render=True,
        compact_only=True,raw_timestamp_sizes_and_benchmark_bars_not_retained_in_compact=True)
    # All gates remain locked unless the ranked model meets inherited development criteria.
    out["holdout_accessed"]=False;out["promotion_eligible"]=False
    return out

if __name__=="__main__":
    p=Path(sys.argv[1]);cohort=json.loads((p/"broad_cohort.json").read_text())
    used={x.split(",")[0] for k in ("inner","sep","oct") for x in (p/f"v6_compact_{k}.txt").read_text().split(";")}
    compact={k:(p/f"v7_compact_{k}.txt").read_text() for k in HASHES}
    print(json.dumps(replay(cohort,used,compact),allow_nan=False))
