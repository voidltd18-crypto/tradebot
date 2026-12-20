"""Selective, private SQLite research extract; never imports live TradeBot.

Run in a maintenance window with an authorised read-only source and a private
destination outside the production disk. The extract is not a model or a live
strategy. It contains proprietary research records; never commit it to Git.
"""
from __future__ import annotations
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time

# Explicit allowlist: no broker order IDs, account IDs, settings, free-text
# payloads, credentials, account balances, or arbitrary JSON.
DECISIONS = ("id","timestamp","symbol","decision","stage","price",
             "confidence","quality","momentum","pullback","spread")
OUTCOMES = ("id","decision_id","symbol","observed_at","entry_price","outcome_price",
            "return_pct","net_return_pct","estimated_cost_pct","due_at","outcome_bar_at",
            "outcome_source","status","horizon_hours")
RICH = ("decision_id","observed_at","relative_volume","gap_pct","distance_vwap_pct",
        "ema9_distance_pct","ema20_distance_pct","ema50_distance_pct","atr_pct",
        "day_range_position","sector_strength","news_score","earnings_days")
TABLES = {"v2_setup_decisions": DECISIONS, "v2_observation_outcomes": OUTCOMES,
          "v9_market_memory": RICH}
REQUIRED = {"v2_setup_decisions": set(DECISIONS),
            "v2_observation_outcomes": set(OUTCOMES),
            "v9_market_memory": {"decision_id","observed_at"}}

def q(name):
    return '"' + name.replace('"','""') + '"'

def extract(source, destination, max_seconds=30, max_rows=500_000, max_bytes=128*1024**2):
    source = Path(source).expanduser().resolve(strict=True)
    destination = Path(destination).expanduser().absolute()
    if not source.is_file() or not 0 < max_seconds <= 120 or not 0 < max_rows <= 1_000_000 or not 0 < max_bytes <= 256*1024**2:
        raise ValueError("Invalid source or extraction limits")
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise ValueError("Choose a new output file in a private existing directory")
    if Path("/var/data") in destination.resolve().parents:
        raise ValueError("Destination must not be on production disk")
    if destination.parent.stat().st_mode & 0o077:
        raise ValueError("Destination directory must be private (0700)")
    deadline = time.monotonic()+max_seconds
    fd, tmp = tempfile.mkstemp(prefix=".supreme-extract-",suffix=".db",dir=destination.parent)
    os.close(fd)
    manifest = {"version":1,"source_read_only":True,"research_only":True,
                "promotion_eligible":False,"started_at":datetime.now(timezone.utc).isoformat(),
                "tables":{},"costs_verified":False,"rich_features_point_in_time_verified":False}
    count=0
    def check():
        if time.monotonic()>=deadline:
            raise TimeoutError("Extraction deadline exceeded")
        if os.path.getsize(tmp)>max_bytes:
            raise ValueError("Extract byte budget exceeded")
    try:
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=1)) as src, closing(sqlite3.connect(tmp,timeout=1)) as dst:
            src.execute("PRAGMA query_only=ON")
            src.execute("PRAGMA cache_size=-4096")
            src.execute("PRAGMA temp_store=FILE")
            src.set_progress_handler(lambda:int(time.monotonic()>=deadline),10000)
            dst.execute("PRAGMA journal_mode=DELETE")
            dst.execute("PRAGMA cache_size=-4096")
            dst.execute("PRAGMA page_size=4096")
            dst.execute("PRAGMA max_page_count="+str(max(1,max_bytes//4096)))
            src.execute("BEGIN")  # one consistent source read transaction
            for table, allowed in TABLES.items():
                check()
                cols = {r[1] for r in src.execute("PRAGMA table_info("+q(table)+")")}
                if not cols and table=="v9_market_memory":
                    manifest["tables"][table]={"present":False}
                    continue
                missing=REQUIRED[table]-cols
                if missing:
                    if table=="v9_market_memory":
                        manifest["tables"][table]={"present":True,"skipped":True,"missing":sorted(missing)}
                        continue
                    raise ValueError("Missing required columns in "+table+": "+",".join(sorted(missing)))
                chosen=[c for c in allowed if c in cols]
                selection=",".join(map(q,chosen))
                # SQLite affinity is deliberately absent: retain original values.
                dst.execute("CREATE TABLE "+q(table)+" ("+selection+")")
                cursor=src.execute("SELECT "+selection+" FROM "+q(table))
                n=0
                while True:
                    check()
                    rows=cursor.fetchmany(256)
                    if not rows:
                        break
                    n+=len(rows); count+=len(rows)
                    if count>max_rows:
                        raise ValueError("Extract row budget exceeded")
                    dst.executemany("INSERT INTO "+q(table)+" VALUES ("+
                                    ",".join("?" for _ in chosen)+")",rows)
                manifest["tables"][table]={"present":True,"rows":n,"columns":chosen,
                                            "omitted_optional":sorted(set(allowed)-cols)}
            src.rollback()  # release reader before publishing
            check()
            dst.execute("CREATE TABLE supreme_manifest (manifest_json TEXT NOT NULL)")
            manifest["total_rows"]=count
            dst.execute("INSERT INTO supreme_manifest VALUES (?)",(json.dumps(manifest,sort_keys=True),))
            dst.commit()
            check()
        os.link(tmp,destination)  # atomic no-overwrite, mode 0600
        return manifest
    finally:
        for suffix in ("","-journal","-wal","-shm"):
            try:
                os.unlink(tmp+suffix)
            except FileNotFoundError:
                pass

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--max-seconds",type=float,default=30)
    p.add_argument("--max-rows",type=int,default=500_000)
    p.add_argument("--max-bytes",type=int,default=128*1024**2)
    a=p.parse_args()
    print(json.dumps(extract(a.source,a.destination,a.max_seconds,a.max_rows,a.max_bytes),indent=2))

if __name__=="__main__":
    main()
