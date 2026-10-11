"""Snapshot SQLite database using the sqlite3 backup API and verify integrity.

Usage:
    python scripts/snapshot_db.py [source_db_path]
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys


def snapshot_database(src_path: Path, backups_dir: Path | None = None) -> tuple[Path, str]:
    if not src_path.exists():
        raise FileNotFoundError(f"Source database not found: {src_path}")

    if backups_dir is None:
        backups_dir = src_path.parent / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)

    utc_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
    dst_path = backups_dir / f"pre-hardening-{utc_str}.db"

    print(f"Backing up {src_path} -> {dst_path} ...")
    src_conn = sqlite3.connect(str(src_path))
    dst_conn = sqlite3.connect(str(dst_path))

    try:
        with dst_conn:
            src_conn.backup(dst_conn)
    finally:
        src_conn.close()

    # Verify integrity of the newly created snapshot
    try:
        cur = dst_conn.cursor()
        cur.execute("PRAGMA integrity_check;")
        rows = cur.fetchall()
        result = "; ".join(r[0] for r in rows)
    finally:
        dst_conn.close()

    return dst_path, result


def main() -> int:
    parser = argparse.ArgumentParser(description="Snapshot database and verify integrity.")
    parser.add_argument(
        "source",
        nargs="?",
        default="data/leadpilot.db",
        help="Path to source SQLite database (default: data/leadpilot.db)",
    )
    args = parser.parse_args()

    src_path = Path(args.source)
    try:
        dst_path, integrity = snapshot_database(src_path)
        print(f"Snapshot created: {dst_path}")
        print(f"PRAGMA integrity_check: {integrity}")
        if integrity == "ok":
            print("Integrity check passed.")
            return 0
        else:
            print(f"Integrity check failed: {integrity}", file=sys.stderr)
            return 1
    except Exception as exc:
        print(f"Error during snapshot: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
