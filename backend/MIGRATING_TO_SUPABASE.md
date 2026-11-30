# One-time SQLite to Supabase migration

The migration copies the local HisabVani database into an **empty** Supabase
PostgreSQL database. It refuses to run when any HisabVani table at the target
already contains records. It never deletes or modifies the SQLite source.

## Before running

1. Keep the app from starting against the destination until after migration.
   The normal FastAPI startup creates the schema and initializes a shop, so a
   Vercel request before migration will make the destination non-empty.
2. Confirm the source backup exists at
   `/tmp/hisabvani-volume-backup.db`. The importer opens it read-only.
3. In Supabase, use the Transaction Pooler connection URI (usually port 6543)
   and include `sslmode=require`. Do not put the URI in a tracked file or pass
   it as a command-line argument.

## Run locally

From the repository root, enter the URI without echoing it or adding it to shell
history, run the script, and clear the variable when it completes:

```bash
read -rsp 'Supabase Transaction Pooler URL: ' MIGRATION_DATABASE_URL
printf '\n'
export MIGRATION_DATABASE_URL
python3 backend/scripts/migrate_sqlite_to_supabase.py \
  --source /tmp/hisabvani-volume-backup.db
unset MIGRATION_DATABASE_URL
```

The script prints verified row counts only; it never prints the URL. A failure
rolls back the destination transaction. If the destination already contains
records, the script stops without importing anything. Fix the destination
state deliberately before considering another run; do not clear it as part of
this procedure.

The migration disables demo seeding in its own process. It creates tables from
the current `Base.metadata`, copies records in FK dependency order, resets
PostgreSQL ID sequences, and checks every source/destination table count before
committing. Keep the SQLite backup and Docker volume as rollback copies until
the migrated application has been checked.
