"""Supreme Phase 1: audit an offline TradeBot SQLite snapshot.

No broker, API credentials, network, live application imports or database writes.
Produces aggregate evidence; does not select securities or create orders.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
from pathlib import Path
import sqlite3

TABLES = {
    "trades": "timestamp",
    "closed_trades": "timestamp",
    "v2_setup_decisions": "timestamp",
    "v2_observation_outcomes": "observed_at",
    "v179_decision_audit": "decision_at",
    "v4_market_dna": "observed_at",
    "v5_replay_runs": "created_at",
    "v6_brain_observations": "observed_at",
    "v9_market_memory": "observed_at",
    "v10_evidence_lineage": "linked_at",
    "trade_replay_points": "observed_at",
}
CORE = ("confidence", "quality", "momentum", "pullback", "spread")
RICH = ("relative_volume", "gap_pct", "distance_vwap_pct",
        "ema9_distance_pct", "ema20_distance_pct", "ema50_distance_pct",
        "atr_pct", "day_range_position", "sector_strength", "news_score",
        "earnings_days")
SOURCES = {"alpaca_historical_1min_close", "alpaca_iex_historical_1min_close"}


def finite(value):
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def utc(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def open_snapshot(path):
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Snapshot must be a regular file")
    if path == Path("/var/data") or Path("/var/data") in path.parents:
        raise ValueError("Use an isolated snapshot, not the live Render disk")
    if Path(str(path) + "-wal").exists() or Path(str(path) + "-shm").exists():
        raise ValueError("Use a closed, consistent SQLite backup; do not copy an active WAL database")
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def columns(conn, table):
    # Only internal constant table names are passed here.
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}


def inventory(conn):
    result = {}
    for name, time_col in TABLES.items():
        cols = columns(conn, name)
        if not cols:
            result[name] = {"present": False}
            continue
        item = {"present": True, "rows": conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]}
        if time_col in cols:
            first, last, missing = conn.execute(
                f'SELECT MIN("{time_col}"),MAX("{time_col}"),'
                f'COALESCE(SUM("{time_col}" IS NULL OR "{time_col}"=\'\'),0) FROM "{name}"'
            ).fetchone()
            item.update(first=first, last=last, missing_timestamp=missing)
        result[name] = item
    return result


def metrics(values):
    n = len(values)
    wins = [x for x in values if x > 0]
    losses = [-x for x in values if x < 0]
    return {"count": n, "wins": len(wins), "losses": len(losses),
            "flat": n-len(wins)-len(losses),
            "mean": sum(values)/n if n else None,
            "sum": sum(values),
            "profit_factor": sum(wins)/sum(losses) if losses else None}


def trade_audit(conn):
    required = {"qty", "entry_price", "exit_price", "pnl", "symbol", "timestamp"}
    cols = columns(conn, "closed_trades")
    if not required <= cols:
        return {"available": False, "missing_fields": sorted(required-cols)}
    groups = defaultdict(list)
    counts = Counter()
    for row in conn.execute("SELECT qty,entry_price,exit_price,pnl,symbol,timestamp FROM closed_trades"):
        qty, entry, exit_price, pnl = (finite(row[k]) for k in ("qty","entry_price","exit_price","pnl"))
        if None in (qty, entry, exit_price, pnl) or qty <= 0 or entry <= 0 or exit_price <= 0 or not row["symbol"] or utc(row["timestamp"]) is None:
            counts["invalid"] += 1
            continue
        counts["valid"] += 1
        asset = "crypto" if "/" in row["symbol"] else "equity_or_other"
        groups[asset + "_all"].append(pnl)
        if qty*entry < 0.01:
            counts["sub_cent_entry_value"] += 1
        else:
            groups[asset + "_excluding_dust"].append(pnl)
    return {"available": True, "quality": dict(counts),
            "explicit_fee_columns": sorted(c for c in cols if "fee" in c.lower() or "commission" in c.lower()),
            "groups_usd": {k: metrics(v) for k,v in sorted(groups.items())},
            "ownership_reconciled": False, "actual_costs_verified": False}


def rich_coverage(conn):
    cols = columns(conn, "v9_market_memory")
    if not cols:
        return {"available": False}
    fields = [f for f in RICH if f in cols]
    total = conn.execute("SELECT COUNT(*) FROM v9_market_memory").fetchone()[0]
    counts = {f: 0 for f in fields}
    if fields:
        for row in conn.execute("SELECT " + ",".join(fields) + " FROM v9_market_memory"):
            for field in fields:
                counts[field] += finite(row[field]) is not None
    return {"available": True, "rows": total, "finite_values": counts,
            "missing_columns": sorted(set(RICH)-cols),
            "point_in_time_verified": False, "used_for_model": False}


def validated_outcomes(conn, horizon, max_delay_minutes, calendar=None):
    dcols, ocols = columns(conn,"v2_setup_decisions"), columns(conn,"v2_observation_outcomes")
    dr = {"id","timestamp","symbol","decision","stage","price",*CORE}
    ore = {"id","decision_id","symbol","observed_at","entry_price","outcome_price","return_pct",
           "net_return_pct","estimated_cost_pct","due_at","outcome_bar_at","outcome_source","status","horizon_hours"}
    if not dr <= dcols or not ore <= ocols:
        return [], {"missing_decision_columns": sorted(dr-dcols), "missing_outcome_columns": sorted(ore-ocols)}
    sql = """SELECT d.id decision_id,d.timestamp decision_at,d.symbol,d.decision,d.stage,d.price,
                    d.confidence,d.quality,d.momentum,d.pullback,d.spread,
                    o.id outcome_id,o.symbol outcome_symbol,o.observed_at,o.entry_price,o.outcome_price,
                    o.return_pct,o.net_return_pct,o.estimated_cost_pct,o.due_at,o.outcome_bar_at,o.outcome_source
             FROM v2_setup_decisions d JOIN v2_observation_outcomes o ON o.decision_id=d.id
             WHERE o.status='COMPLETE' AND o.horizon_hours=? ORDER BY d.timestamp,d.id,o.id"""
    rejects = Counter()
    seen = set()
    labels = []
    total = 0
    for r in conn.execute(sql,(horizon,)):
        total += 1
        start, observed, due, bar = (utc(r[k]) for k in ("decision_at","observed_at","due_at","outcome_bar_at"))
        entry, exit_price, raw, net, cost, decision_price = (
            finite(r[k]) for k in ("entry_price","outcome_price","return_pct","net_return_pct","estimated_cost_pct","price"))
        features = {k: finite(r[k]) for k in CORE}
        reason = None
        symbol = str(r["symbol"] or "").strip().upper()
        if not symbol or symbol != str(r["outcome_symbol"] or "").strip().upper():
            reason = "symbol_mismatch"
        elif "/" in symbol:
            reason = "crypto_separate_research"
        elif not all((start, observed, due, bar)) or observed < start or observed-start > timedelta(minutes=5) or due <= observed:
            reason = "invalid_timestamps"
        elif symbol == "SPCX" and start < datetime(2026,6,12,tzinfo=timezone.utc):
            reason = "spcx_prior_issuer"
        elif calendar is not None and calendar.check(observed,due,horizon):
            reason = calendar.check(observed,due,horizon)
        elif calendar is None and abs((due-observed).total_seconds()-horizon*3600)>300:
            reason = "horizon_mismatch"
        elif r["outcome_source"] not in SOURCES or not (due <= bar <= due+timedelta(minutes=max_delay_minutes)):
            reason = "unverified_checkpoint"
        elif None in (entry,exit_price,raw,net,cost,decision_price) or min(entry,exit_price,decision_price)<=0 or cost<0:
            reason = "invalid_prices_or_cost"
        elif abs(entry/decision_price-1)>0.0002 or abs((exit_price/entry-1)*100-raw)>0.02 or abs(raw-cost-net)>0.02:
            reason = "return_or_entry_mismatch"
        elif any(v is None for v in features.values()) or not 0<=features["confidence"]<=1 or features["spread"]<0:
            reason = "invalid_features"
        if reason:
            rejects[reason] += 1
            continue
        # One observation per symbol/UTC half-hour and fixed horizon, independent
        # of version-specific sample_key formatting. This limits repeated scans;
        # it does not make market observations statistically independent.
        key = (symbol, int(start.timestamp())//1800)
        if key in seen:
            rejects["repeated_symbol_time_bucket"] += 1
            continue
        seen.add(key)
        label = {"decision_id":r["decision_id"],"outcome_id":r["outcome_id"],
                 "start":start,"end":bar,"symbol":symbol,"stage":str(r["stage"] or "unknown"),
                 "decision":str(r["decision"] or "unknown"),"net_return_pct":net,
                 "features":features,"source":r["outcome_source"]}
        labels.append(label)
    return labels, {"joined_complete_rows":total,"accepted_rows":len(labels),
                    "excluded":dict(rejects),
                    "source_counts":dict(Counter(x["source"] for x in labels)),
                    "cost_is_estimated":True,"horizon_policy":"verified_session_calendar" if calendar else "provisional_elapsed_only"}


def chronological_split(labels):
    """Whole UTC dates; purge any observation whose label reaches the next split."""
    days = sorted({x["start"].date() for x in labels})
    if len(days)<5:
        return {"ready":False,"reason":"fewer_than_five_distinct_observation_dates","dates":len(days)}
    a,b = days[int(len(days)*0.6)],days[int(len(days)*0.8)]
    first = datetime.combine(a,datetime.min.time(),tzinfo=timezone.utc)
    second = datetime.combine(b,datetime.min.time(),tzinfo=timezone.utc)
    splits = {"train":[],"validation":[],"test":[]}
    purged = 0
    for row in labels:
        start,end = row["start"],row["end"]
        if start<first:
            if end>=first:
                purged+=1
                continue
            key="train"
        elif start<second:
            if end>=second:
                purged+=1
                continue
            key="validation"
        else:
            key="test"
        splits[key].append(row)
    # Only the training partition is used for exploratory gate diagnostics.
    stages = defaultdict(list)
    for row in splits["train"]:
        if row["decision"].upper()=="REJECTED":
            stages[row["stage"]].append(row["net_return_pct"])
    # No validation or test outcomes are reported here.
    return {"ready":all(splits.values()),"dates":len(days),"validation_starts":first.isoformat(),
            "test_starts":second.isoformat(),"purged":purged,
            "counts":{k:len(v) for k,v in splits.items()},
            "test_performance_reported":False,
            "training_rejected_stage_outcomes":{k:metrics(v) for k,v in sorted(stages.items())}}


def hash_file(path):
    digest=hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit(path, horizon=24, max_delay_minutes=15):
    if horizon<=0 or max_delay_minutes<0:
        raise ValueError("Invalid horizon or checkpoint delay")
    path=Path(path).expanduser().resolve(strict=True)
    before=hash_file(path)
    with closing(open_snapshot(path)) as conn:
        conn.execute("BEGIN")
        tables=inventory(conn)
        labels,quality=validated_outcomes(conn,horizon,max_delay_minutes)
        trades=trade_audit(conn)
        rich=rich_coverage(conn)
        split=chronological_split(labels)
        conn.rollback()
    after=hash_file(path)
    if after!=before or Path(str(path)+"-wal").exists() or Path(str(path)+"-shm").exists():
        raise ValueError("Snapshot changed during audit; discard results and take a consistent backup")
    return {"schema_version":1,"snapshot_sha256":after,"read_only":True,
            "live_execution":False,"horizon_hours":horizon,"max_checkpoint_delay_minutes":max_delay_minutes,
            "tables":tables,"trade_audit":trades,"outcomes":quality,"rich_coverage":rich,
            "split":split,"promotion_eligible":False,
            "limitations":["Costs estimated, not broker-reconciled","Ownership unverified",
                           "Overlapping observations are correlated","No continuous bar or quote coverage audit",
                           "Historical holdout may have been seen by legacy research; fresh holdout required"]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot",help="Path to a closed consistent SQLite backup, outside production")
    parser.add_argument("--horizon-hours",type=int,default=24)
    parser.add_argument("--max-delay-minutes",type=int,default=15)
    args=parser.parse_args()
    print(json.dumps(audit(args.snapshot,args.horizon_hours,args.max_delay_minutes),indent=2,allow_nan=False,sort_keys=True))


if __name__=="__main__":
    main()
