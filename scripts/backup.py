"""Consistent local backup of the SQLite database and user asset library.

Usage:
    python scripts/backup.py --output backups
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "runtime" / "residential-design.db"
DEFAULT_ASSETS = ROOT / "data" / "runtime" / "user_assets.json"


def backup_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


def main() -> None:
    parser = argparse.ArgumentParser(description="Back up Residential Design runtime data")
    parser.add_argument("--output", default="backups", help="backup directory")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite path")
    parser.add_argument("--assets", default=str(DEFAULT_ASSETS), help="user asset JSON path")
    args = parser.parse_args()

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = (ROOT / args.output / stamp) if not Path(args.output).is_absolute() else Path(args.output) / stamp
    target.mkdir(parents=True, exist_ok=True)

    db = Path(args.db)
    if db.is_file():
        backup_database(db, target / "residential-design.db")
        print(f"database -> {target / 'residential-design.db'}")
    else:
        print(f"database not found: {db}")

    assets = Path(args.assets)
    if assets.is_file():
        shutil.copy2(assets, target / "user_assets.json")
        print(f"assets   -> {target / 'user_assets.json'}")
    else:
        print(f"assets not found: {assets}")

    print(f"backup complete: {target}")


if __name__ == "__main__":
    main()
