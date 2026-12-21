"""Local research-only supervisor. No service creation, orders, or DB writes."""
import argparse
from datetime import date
import json
import os
from pathlib import Path

from . import prospective_capture_v19 as capture

def readiness(folder):
    path=Path(folder).expanduser().resolve()
    # Cannot prove persistence automatically; operator must confirm host storage.
    ephemeral=any(path==Path(p) or Path(p) in path.parents for p in ("/tmp","/var/tmp","/dev/shm"))
    return dict(private_archive_path_exists=path.is_dir(),archive_writable=os.access(path,os.W_OK) and path.is_dir(),
                known_ephemeral_path=ephemeral,private_archive_permissions=(path.is_dir() and (os.name!="posix" or path.stat().st_mode & 0o077 == 0)),existing_credentials_present=all(bool(os.environ.get(k)) for k in
                    ("APCA_API_KEY_ID","APCA_API_SECRET_KEY")),
                manifest_sha256=capture.contract.digest(capture.MANIFEST),
                persistence_and_clock_verified=False,sip_entitlement_verified=False,
                actual_capture_started=False,promotion_eligible=False)

def run(day,folder):
    if capture.now().astimezone(capture.NY).date()!=day or day.isoformat() not in capture.MANIFEST["sessions"]:
        raise RuntimeError("Only the actual frozen January session may run")
    check=readiness(folder)
    if not check["private_archive_path_exists"] or not check["archive_writable"] or check["known_ephemeral_path"] or not check["private_archive_permissions"] or not check["existing_credentials_present"]:
        raise RuntimeError("Isolated writable archive and existing credentials required")
    # Frozen V19 skips every already-created slot, including partial slots.
    # Resume only to later slots; never retry/backfill an attempted slot.
    for _ in capture.HOURS:
        try:
            capture.run_day(day,Path(folder).expanduser().resolve())
            return capture.audit_folder(folder,capture.now())
        except (OSError,RuntimeError,ValueError,KeyError,ArithmeticError):
            print("Recorder stopped: prior slot retained; checking subsequent slots only",flush=True)
    return capture.audit_folder(folder,capture.now())

def main():
    p=argparse.ArgumentParser();p.add_argument("--archive-folder",required=True)
    p.add_argument("--preflight",action="store_true");p.add_argument("--day")
    a=p.parse_args()
    if a.preflight:print(json.dumps(readiness(a.archive_folder)));return
    if not a.day:p.error("Supply --preflight or an explicit --day")
    print(json.dumps(run(date.fromisoformat(a.day),a.archive_folder)))

if __name__=="__main__":main()
