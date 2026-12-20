"""Build a chronological, provisional research dataset from a closed extract."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from .session_labels import Calendar
from .evidence import CORE, chronological_split, hash_file, open_snapshot, utc, validated_outcomes

def build(source, destination, horizon=24, calendar_path=None):
    if horizon not in (1,24,72,120):
        raise ValueError("Unsupported horizon")
    source=Path(source).resolve(strict=True)
    destination=Path(destination).absolute()
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise ValueError("Output must be a new file")
    if destination.parent.stat().st_mode & 0o077 or Path("/var/data") in destination.resolve().parents:
        raise ValueError("Require private offline directory")
    # Do not hash or process the live database.
    with closing(open_snapshot(source)) as src:
        before=hash_file(source)
        src.execute("BEGIN")
        if src.execute("SELECT 1 FROM sqlite_master WHERE name='supreme_batch_state'").fetchone():
            raise ValueError("Incomplete batch extract")
        if src.execute("SELECT 1 FROM sqlite_master WHERE name='supreme_manifest'").fetchone():
            source_manifest=json.loads(src.execute("SELECT manifest_json FROM supreme_manifest").fetchone()[0])
            if source_manifest.get("mutable_outcomes_reconciliation_required"):
                raise ValueError("Non-atomic outcomes require independent reconciliation")
        calendar=Calendar.from_csv(calendar_path) if calendar_path else None
        labels,quality=validated_outcomes(src,horizon,15,calendar)
        summary=chronological_split(labels)
        src.rollback()
    if before!=hash_file(source) or any(Path(str(source)+s).exists() for s in ("-wal","-shm")):
        raise ValueError("Source changed")
    if not summary.get("ready"):
        raise ValueError("Dataset has no usable chronological split: "+json.dumps(summary))
    first=utc(summary["validation_starts"])
    second=utc(summary["test_starts"])
    # Full model comparison is still provisional: no legacy history is claimed
    # independent. Use genuinely fresh future observations before promotion.
    fd,tmp=tempfile.mkstemp(prefix=".supreme-clean-",suffix=".db",dir=destination.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(tmp)) as dst:
            dst.executescript("""
            CREATE TABLE features(decision_id INTEGER PRIMARY KEY, symbol TEXT NOT NULL,
              decision_at TEXT NOT NULL, partition TEXT NOT NULL CHECK(partition IN ('train','validation','test')),
              confidence REAL NOT NULL, quality REAL NOT NULL, momentum REAL NOT NULL,
              pullback REAL NOT NULL, spread REAL NOT NULL);
            CREATE TABLE targets(decision_id INTEGER PRIMARY KEY REFERENCES features(decision_id),
              outcome_id INTEGER NOT NULL, checkpoint_at TEXT NOT NULL, source TEXT NOT NULL,
              estimated_net_return_pct REAL NOT NULL);
            CREATE TABLE legacy_diagnostics(decision_id INTEGER PRIMARY KEY, stage TEXT, decision TEXT);
            CREATE TABLE manifest(manifest_json TEXT NOT NULL);
            """)
            dst.execute("PRAGMA foreign_keys=ON")
            counts={k:0 for k in ("train","validation","test")}
            for r in labels:
                t,end=r["start"],r["end"]
                if t<first:
                    if end>=first: continue
                    part="train"
                elif t<second:
                    if end>=second: continue
                    part="validation"
                else:
                    part="test"
                counts[part]+=1
                i=r["decision_id"]
                dst.execute("INSERT INTO features VALUES (?,?,?,?,?,?,?,?,?)",
                            (i,r["symbol"],t.isoformat(),part,*(r["features"][k] for k in CORE)))
                dst.execute("INSERT INTO targets VALUES (?,?,?,?,?)",
                            (i,r["outcome_id"],end.isoformat(),r["source"],r["net_return_pct"]))
                if part=="train":
                    dst.execute("INSERT INTO legacy_diagnostics VALUES (?,?,?)",(i,r["stage"],r["decision"]))
            if counts!=summary["counts"]:
                raise RuntimeError("Split mismatch")
            manifest={"version":1,"source_sha256":before,"horizon_hours":horizon,
                      "quality":quality,"split":summary,"feature_columns":list(CORE),
                      "estimated_costs_only":True,"rich_features_excluded":True,
                      "fresh_holdout_required":True,"promotion_eligible":False,
                      "calendar_sha256":hash_file(Path(calendar_path)) if calendar_path else None,
                      "test_access_policy":"Do not read targets for test until selection frozen"}
            dst.execute("INSERT INTO manifest VALUES (?)",(json.dumps(manifest,sort_keys=True),))
            dst.commit()
        os.link(tmp,destination)
        return manifest
    finally:
        for suffix in ("","-journal","-wal","-shm"):
            try: os.unlink(tmp+suffix)
            except FileNotFoundError: pass

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--horizon",type=int,default=24)
    p.add_argument("--calendar",help="Independently verified UTC open/close CSV")
    a=p.parse_args()
    print(json.dumps(build(a.source,a.destination,a.horizon,a.calendar),indent=2,allow_nan=False))

if __name__=="__main__":
    main()
