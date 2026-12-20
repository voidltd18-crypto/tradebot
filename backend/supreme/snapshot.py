"""Create a private, consistent SQLite backup from a read-only source.

Operator-run only, ideally outside the trading session. Never upload the
result to the repository or an unauthenticated HTTP endpoint.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import time


def backup_database(source, destination, max_seconds=120):
    source=Path(source).expanduser().resolve(strict=True)
    destination=Path(destination).expanduser().absolute()
    if not source.is_file() or max_seconds<=0:
        raise ValueError("Invalid source or timeout")
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise ValueError("Choose a new file in an existing private directory")
    # The output must not be anywhere on the production disk.
    if Path("/var/data") in destination.resolve().parents:
        raise ValueError("Choose a destination outside the production disk")
    fd, tmp=tempfile.mkstemp(prefix=".supreme-",suffix=".db",dir=destination.parent)
    os.close(fd)
    try:
        deadline=time.monotonic()+max_seconds
        def progress(status, remaining, total):
            if time.monotonic()>deadline:
                raise TimeoutError("SQLite backup exceeded its time budget")
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=2)) as src:
            src.execute("PRAGMA query_only=ON")
            with closing(sqlite3.connect(tmp,timeout=2)) as dst:
                src.backup(dst,pages=256,progress=progress,sleep=.05)
                mode=dst.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
                if mode.lower()!="delete":
                    raise RuntimeError("Could not make a self-contained backup")
        # Atomic no-overwrite publication, mode 0600 from mkstemp.
        os.link(tmp,destination)
        return destination
    finally:
        for suffix in ("","-wal","-shm","-journal"):
            try:
                os.unlink(tmp+suffix)
            except FileNotFoundError:
                pass


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--max-seconds",type=float,default=120)
    args=p.parse_args()
    print(backup_database(args.source,args.destination,args.max_seconds))


if __name__=="__main__":
    main()
