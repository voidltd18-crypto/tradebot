"""Resume a bounded, read-only extraction into a private SQLite file.

Each keyset batch has its own read transaction. Rows may have changed between
batches, so the result is NOT a point-in-time snapshot; reconcile mutable
outcomes before using it for training. No orders or production writes.
"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import time

from .extract import TABLES, REQUIRED, q

MAX_ROWS=500_000
MAX_BYTES=128*1024**2

def step(source, destination, rows_per_batch=2000, seconds=5):
    source=Path(source).resolve(strict=True)
    dstpath=Path(destination).absolute()
    if not 1<=rows_per_batch<=10000 or not 0<seconds<=10:
        raise ValueError("Unsafe batch budget")
    if Path("/var/data") in dstpath.resolve().parents or dstpath.is_symlink() or not dstpath.parent.is_dir() or dstpath.parent.stat().st_mode & 0o077:
        raise ValueError("Use a private directory outside live disk")
    if dstpath.resolve()==source:
        raise ValueError("Source cannot be destination")
    identity=[source.stat().st_dev,source.stat().st_ino]
    if not dstpath.exists():
        fd=os.open(dstpath,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        os.close(fd)
    if dstpath.stat().st_mode & 0o077:
        raise ValueError("Output is not private")
    end=time.monotonic()+seconds
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=1)) as src, closing(sqlite3.connect(dstpath,timeout=1)) as dst:
        src.execute("PRAGMA query_only=ON")
        src.execute("PRAGMA cache_size=-4096")
        src.set_progress_handler(lambda:int(time.monotonic()>=end),1000)
        dst.execute("PRAGMA journal_mode=DELETE")
        dst.execute("PRAGMA cache_size=-4096")
        dst.execute("PRAGMA max_page_count="+str(MAX_BYTES//4096))
        if dst.execute("SELECT 1 FROM sqlite_master WHERE name='supreme_manifest'").fetchone():
            raise ValueError("Completed extract cannot be resumed")
        dst.execute("CREATE TABLE IF NOT EXISTS supreme_batch_state (state_json TEXT NOT NULL)")
        old=dst.execute("SELECT state_json FROM supreme_batch_state").fetchone()
        if old:
            state=json.loads(old[0])
            if state["source_identity"]!=identity:
                raise ValueError("Source file changed identity")
        else:
            state={"version":1,"source_identity":identity,"started_at":datetime.now(timezone.utc).isoformat(),"tables":{}}
            with dst:
                for table,allowed in TABLES.items():
                    present={r[1] for r in src.execute("PRAGMA table_info("+q(table)+")")}
                    if not REQUIRED[table]<=present:
                        raise ValueError("Required columns missing: "+table)
                    cols=[x for x in allowed if x in present]
                    # rowid is the source key; capture high-water mark once.
                    upper=src.execute("SELECT max(rowid) FROM "+q(table)).fetchone()[0] or 0
                    dst.execute("CREATE TABLE "+q(table)+" ("+",".join(map(q,cols))+")")
                    state["tables"][table]={"present":True,"columns":cols,"omitted_optional":sorted(set(allowed)-present),"upper":upper,"cursor":0,"rows":0,"done":False}
                dst.execute("INSERT INTO supreme_batch_state VALUES (?)",(json.dumps(state),))
        state_tables=state["tables"]
        for table,meta in state_tables.items():
            if meta["done"]: continue
            cols=meta["columns"]
            sql="SELECT rowid,"+",".join(map(q,cols))+" FROM "+q(table)+" WHERE rowid>? AND rowid<=? ORDER BY rowid LIMIT ?"
            src.execute("BEGIN")
            try:
                batch=src.execute(sql,(meta["cursor"],meta["upper"],rows_per_batch)).fetchall()
            finally:
                src.rollback()
            if time.monotonic()>=end:
                raise TimeoutError("Source batch exceeded time budget")
            if sum(x["rows"] for x in state_tables.values())+len(batch)>MAX_ROWS:
                raise ValueError("Row cap exceeded")
            if batch:
                with dst:
                    dst.executemany("INSERT INTO "+q(table)+" (rowid,"+",".join(map(q,cols))+") VALUES ("+",".join("?" for _ in range(len(cols)+1))+")",batch)
                    meta["rows"]+=len(batch)
                    meta["cursor"]=batch[-1][0]
                    meta["done"]=meta["cursor"]>=meta["upper"]
                    dst.execute("UPDATE supreme_batch_state SET state_json=?",(json.dumps(state),))
            else:
                meta["done"]=True
                with dst: dst.execute("UPDATE supreme_batch_state SET state_json=?",(json.dumps(state),))
            break
        complete=all(x["done"] for x in state_tables.values())
        if complete:
            manifest={"version":1,"format":"bounded_keyset_nonatomic_v1","source_read_only":True,
                      "research_only":True,"promotion_eligible":False,"point_in_time_snapshot":False,
                      "mutable_outcomes_reconciliation_required":True,"costs_verified":False,
                      "rich_features_point_in_time_verified":False,"started_at":state["started_at"],
                      "finished_at":datetime.now(timezone.utc).isoformat(),"tables":state_tables,
                      "total_rows":sum(x["rows"] for x in state_tables.values())}
            with dst:
                dst.execute("CREATE TABLE supreme_manifest (manifest_json TEXT NOT NULL)")
                dst.execute("INSERT INTO supreme_manifest VALUES (?)",(json.dumps(manifest,sort_keys=True),))
                dst.execute("DROP TABLE supreme_batch_state")
        return {"complete":complete,"tables":{k:{"rows":v["rows"],"cursor":v["cursor"],"upper":v["upper"],"done":v["done"]} for k,v in state_tables.items()}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--rows",type=int,default=2000)
    p.add_argument("--seconds",type=float,default=5)
    a=p.parse_args()
    print(json.dumps(step(a.source,a.destination,a.rows,a.seconds),sort_keys=True))

if __name__=="__main__":
    main()
