"""Import a closed allowlisted extract into the dedicated research database.

Use a connection URL entered at a hidden prompt, never via CLI args or Git.
The endpoint/database are pinned; connection needs TLS. All rows and the
manifest commit together, or none do. No production connection permitted.
"""
from contextlib import closing
from getpass import getpass
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import argparse
import csv
import io
import json

from .extract import TABLES, REQUIRED, q
from .evidence import hash_file, open_snapshot

HOST = "ep-nameless-rice-bj76rnge.c-3.eu-west-2.aws.neon.tech"
DATABASE = "supreme_research"

def validate_url(url):
    x=urlsplit(url)
    if (x.scheme not in ("postgres","postgresql") or x.hostname!=HOST
        or x.path!="/"+DATABASE or x.port not in (None,5432) or x.fragment
        or not x.username or not x.password):
        raise ValueError("Not the pinned SUPREME research endpoint/database")
    opts=parse_qs(x.query,keep_blank_values=True)
    if set(opts)-{"sslmode","channel_binding"}:
        raise ValueError("Unexpected connection options")
    if opts.get("sslmode") not in (["require"],["verify-ca"],["verify-full"]):
        raise ValueError("TLS is required")

def verify_extract(src):
    manifest=json.loads(src.execute("SELECT manifest_json FROM supreme_manifest").fetchone()[0])
    if manifest.get("source_read_only") is not True or manifest.get("research_only") is not True or manifest.get("promotion_eligible") is not False:
        raise ValueError("Unrecognised source manifest")
    actual={r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if actual-set(TABLES)-{"supreme_manifest"}:
        raise ValueError("Unexpected tables")
    total=0
    for table,allowed in TABLES.items():
        meta=manifest["tables"][table]
        if table not in actual:
            if table!="v9_market_memory" or (meta.get("present") and not meta.get("skipped")):
                raise ValueError("Missing extract table")
            continue
        cols=[r[1] for r in src.execute("PRAGMA table_info("+q(table)+")")]
        if cols!=meta["columns"] or not set(cols)<=set(allowed) or not REQUIRED[table]<=set(cols):
            raise ValueError("Unexpected columns")
        n=src.execute("SELECT count(*) FROM "+q(table)).fetchone()[0]
        if n!=meta["rows"]:
            raise ValueError("Count mismatch")
        total+=n
    if not 0<total<=500000 or total!=manifest["total_rows"]:
        raise ValueError("Unexpected row count")
    return manifest

def upload(path,url,connect):
    validate_url(url)
    path=Path(path).resolve(strict=True)
    if path.stat().st_size>128*1024**2:
        raise ValueError("File exceeds agreed limit")
    with closing(open_snapshot(path)) as src:
        digest=hash_file(path)
        src.execute("BEGIN")
        manifest=verify_extract(src)
        total=manifest["total_rows"]
        with closing(connect(url,connect_timeout=10,sslmode="verify-full")) as dst:
            try:
                with dst.cursor() as c:
                    c.execute("SET LOCAL statement_timeout='60s'")
                    c.execute("SELECT current_database()")
                    if c.fetchone()[0]!=DATABASE:
                        raise ValueError("Wrong database")
                    c.execute("INSERT INTO supreme.imports(snapshot_sha256,manifest,row_count) VALUES (%s,%s::jsonb,%s)",(digest,json.dumps(manifest,allow_nan=False),total))
                    sent=0
                    for table,meta in manifest["tables"].items():
                        if not meta.get("present") or meta.get("skipped"): continue
                        cols=meta["columns"]
                        cursor=src.execute("SELECT "+",".join(map(q,cols))+" FROM "+q(table)+" ORDER BY rowid")
                        ordinal=0
                        while rows:=cursor.fetchmany(5000):
                            batch=[]
                            for row in rows:
                                ordinal+=1
                                batch.append((digest,table,ordinal,json.dumps(list(row),allow_nan=False)))
                            stream=io.StringIO()
                            csv.writer(stream).writerows(batch)
                            stream.seek(0)
                            copy_sql="COPY supreme.records (snapshot_sha256,source_table,ordinal,values_json) FROM STDIN WITH (FORMAT CSV)"
                            if hasattr(c,"copy_expert"):
                                c.copy_expert(copy_sql,stream)
                            else:
                                with c.copy(copy_sql) as cp:
                                    cp.write(stream.getvalue())
                            sent+=len(batch)
                        if ordinal!=meta["rows"]: raise ValueError("Import count mismatch")
                    c.execute("SELECT count(*) FROM supreme.records WHERE snapshot_sha256=%s",(digest,))
                    if sent!=total or c.fetchone()[0]!=total or hash_file(path)!=digest:
                        raise ValueError("Import reconciliation failed")
                dst.commit()
            except BaseException:
                dst.rollback()
                raise
        src.rollback()
    return {"snapshot_sha256":digest,"row_count":total,"database":DATABASE}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("extract")
    a=p.parse_args()
    try: import psycopg as driver
    except ImportError: import psycopg2 as driver
    url=getpass("SUPREME research connection URL (hidden): ")
    try:
        print(json.dumps(upload(a.extract,url,driver.connect)))
    except Exception as e:
        # Driver messages may contain connection information; show class only.
        raise SystemExit("Import aborted: "+type(e).__name__) from None

if __name__=="__main__":
    main()
