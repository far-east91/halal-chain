"""Daily backup of data/: ledger, keys, accounts, files, scan and report databases.

  python scripts/backup.py --data data --dest /home/halal/backups --keep 14

SQLite databases are copied with the online backup API, so a backup taken while the server
is running is consistent. Archives are written 0600 (they hold signing keys and password
hashes); copy them off the server too, e.g. with rclone or rsync.
"""
import argparse
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from ledger import Ledger  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(HERE, "..", "data"))
    ap.add_argument("--dest", required=True)
    ap.add_argument("--keep", type=int, default=14, help="number of archives to keep")
    a = ap.parse_args()
    data = os.path.realpath(a.data)
    os.makedirs(a.dest, mode=0o700, exist_ok=True)

    led = Ledger(data)
    problems = led.check_integrity(led.load()) if os.path.exists(led.file) else ["no ledger"]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"halal-chain-{stamp}{'-INTEGRITY-FAIL' if problems else ''}.tar.gz"

    with tempfile.TemporaryDirectory() as tmp:
        snap = os.path.join(tmp, "data")
        shutil.copytree(data, snap, ignore=shutil.ignore_patterns("*.db", "*.db-journal", "*.db-wal", "*.db-shm"))
        for root, _, files in os.walk(data):
            for f in files:
                if f.endswith(".db"):
                    src = os.path.join(root, f)
                    dst = os.path.join(snap, os.path.relpath(src, data))
                    with sqlite3.connect(src) as s, sqlite3.connect(dst) as d:
                        s.backup(d)
        out = os.path.join(a.dest, name)
        fd = os.open(out + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh, tarfile.open(fileobj=fh, mode="w:gz") as tar:
            tar.add(snap, arcname="data")
        os.replace(out + ".part", out)

    old = sorted(f for f in os.listdir(a.dest) if f.startswith("halal-chain-") and f.endswith(".tar.gz"))
    for f in old[:-a.keep] if a.keep > 0 else []:
        os.remove(os.path.join(a.dest, f))
    size = os.path.getsize(out) / 1024
    print(f"backup {out} ({size:,.0f} KB); ledger {'INTEGRITY FAIL: ' + '; '.join(problems) if problems else 'intact'}; kept {min(len(old), a.keep)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
