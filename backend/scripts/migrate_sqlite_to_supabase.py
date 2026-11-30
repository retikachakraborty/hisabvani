#!/usr/bin/env python3
"""One-time SQLite to Supabase PostgreSQL migration.

Run locally from the repository root without putting the URL in shell history:

    read -rsp 'Supabase pooler URL: ' MIGRATION_DATABASE_URL; echo
    export MIGRATION_DATABASE_URL
    python backend/scripts/migrate_sqlite_to_supabase.py \
      --source /tmp/hisabvani-volume-backup.db
    unset MIGRATION_DATABASE_URL

Use the Supabase Transaction Pooler URI (usually port 6543) with sslmode=require.
The script reads the SQLite source in read-only mode, never prints the URL, and
refuses to continue if any HisabVani destination table already has records.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AUTO_SEED_DEMO"] = "false"

from app.services.sqlite_migration import MigrationError, migrate_from_environment


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy HisabVani SQLite records to Supabase PostgreSQL once.")
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("/tmp/hisabvani-volume-backup.db"),
        help="read-only SQLite backup file (default: /tmp/hisabvani-volume-backup.db)",
    )
    args = parser.parse_args()

    try:
        counts = migrate_from_environment(args.source)
    except MigrationError as exc:
        print(f"Migration stopped: {exc}", file=sys.stderr)
        return 1

    print("Migration completed. Verified source and destination row counts:")
    for table_name, count in counts.items():
        print(f"  {table_name}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
