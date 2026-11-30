"""One-time, transactional import from the local SQLite database to PostgreSQL."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote, quote_plus

from sqlalchemy import func, insert, inspect, select, text
from sqlalchemy.engine import Engine, URL, make_url

from ..database import Base, _engine_options, normalize_database_url
from .. import models as _models  # noqa: F401 - registers every mapped table


class MigrationError(RuntimeError):
    """A safe-to-display migration failure without connection details."""


class DestinationNotEmpty(MigrationError):
    """The target already contains HisabVani application rows."""


def _safe_error_detail(exc: Exception, database_urls=()) -> str:
    """Include useful driver diagnostics after removing URL and conninfo secrets."""
    original = getattr(exc, "orig", None)
    detail = str(original if original is not None else exc)

    # Replace complete URLs first, including credentials and query parameters.
    detail = re.sub(
        r"(?i)\b(?:postgres(?:ql)?(?:\+[a-z0-9_]+)?|sqlite(?:\+[a-z0-9_]+)?)://[^\s'\"<>]+",
        "[DATABASE_URL]",
        detail,
    )

    # Also redact common libpq keyword/value connection strings.
    conninfo_keys = (
        "password|passwd|user|username|host|hostaddr|hostname|port|dbname|database|"
        "sslmode|sslrootcert|sslcert|sslkey|gssencmode|channel_binding|connect_timeout|"
        "keepalives(?:_idle|_interval|_count)?|options|application_name|service|"
        "target_session_attrs|require_auth"
    )
    detail = re.sub(
        rf"(?i)\b({conninfo_keys})\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^,\s;]+)",
        r"\1=[REDACTED]",
        detail,
    )

    # Driver messages sometimes render connection values outside conninfo
    # syntax (for example: server at "host", port 6543, user "postgres").
    sensitive_values: set[str] = set()
    for candidate in database_urls:
        try:
            url = candidate if isinstance(candidate, URL) else make_url(str(candidate))
        except Exception:
            continue
        values = [url.username, url.password, url.host, url.database]
        if url.port is not None:
            values.append(str(url.port))
        for value in url.query.values():
            values.extend(value if isinstance(value, tuple) else (value,))
        for value in values:
            if value is None:
                continue
            raw_value = str(value)
            sensitive_values.add(raw_value)
            sensitive_values.add(quote(raw_value, safe=""))
            sensitive_values.add(quote_plus(raw_value, safe=""))
    for value in sorted((v for v in sensitive_values if v), key=len, reverse=True):
        detail = re.sub(re.escape(value), "[REDACTED]", detail, flags=re.IGNORECASE)

    return " ".join(detail.split())[:500]


TABLE_ORDER = (
    "shops",
    "customers",
    "suppliers",
    "products",
    "sessions",
    "transactions",
    "transaction_items",
)


def _tables_in_order():
    metadata_tables = {table.name: table for table in Base.metadata.sorted_tables}
    if set(metadata_tables) != set(TABLE_ORDER):
        raise MigrationError("The migration table order does not match the SQLAlchemy model tables.")
    return [metadata_tables[name] for name in TABLE_ORDER]


def _destination_counts(connection, tables) -> dict[str, int]:
    return {
        table.name: int(connection.scalar(select(func.count()).select_from(table)) or 0)
        for table in tables
    }


def _reset_postgres_sequences(connection, tables) -> None:
    for table in tables:
        primary_key = list(table.primary_key.columns)
        if len(primary_key) != 1 or primary_key[0].name != "id":
            continue
        sequence_name = connection.scalar(
            text("SELECT pg_get_serial_sequence(:table_name, 'id')"),
            {"table_name": table.name},
        )
        if not sequence_name:
            continue
        max_id = connection.scalar(select(func.max(table.c.id)))
        connection.execute(
            text(
                "SELECT setval(CAST(:sequence_name AS regclass), :next_value, :is_called)"
            ),
            {
                "sequence_name": sequence_name,
                "next_value": int(max_id) if max_id is not None else 1,
                "is_called": max_id is not None,
            },
        )


def migrate_engines(source_engine: Engine, destination_engine: Engine) -> dict[str, int]:
    """Import all mapped rows, atomically, into an empty destination."""
    if source_engine.dialect.name != "sqlite":
        raise MigrationError("The source database must be SQLite.")
    if destination_engine.dialect.name not in {"postgresql", "sqlite"}:
        raise MigrationError("The destination database must be PostgreSQL.")

    tables = _tables_in_order()
    source_inspector = inspect(source_engine)
    missing_source_tables = [t.name for t in tables if not source_inspector.has_table(t.name)]
    if missing_source_tables:
        raise MigrationError("The source database is missing one or more expected HisabVani tables.")

    try:
        with source_engine.connect() as source_connection:
            source_connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            violations = source_connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise MigrationError("The source database contains foreign-key violations.")

            source_counts = {
                table.name: int(source_connection.scalar(select(func.count()).select_from(table)) or 0)
                for table in tables
            }
            rows_by_table: dict[str, list[dict[str, Any]]] = {
                table.name: [dict(row) for row in source_connection.execute(select(table)).mappings()]
                for table in tables
            }

        with destination_engine.begin() as destination_connection:
            # DDL runs on this transaction's connection and rolls back together
            # with data import if any validation or insert fails.
            Base.metadata.create_all(bind=destination_connection)
            existing_counts = _destination_counts(destination_connection, tables)
            if any(existing_counts.values()):
                populated_tables = [name for name, count in existing_counts.items() if count]
                raise DestinationNotEmpty(
                    "Destination already contains HisabVani records in: " + ", ".join(populated_tables)
                )

            for table in tables:
                rows = rows_by_table[table.name]
                if rows:
                    destination_connection.execute(insert(table), rows)

            if destination_engine.dialect.name == "postgresql":
                _reset_postgres_sequences(destination_connection, tables)

            destination_counts = _destination_counts(destination_connection, tables)
            mismatches = [
                name for name in source_counts
                if source_counts[name] != destination_counts[name]
            ]
            if mismatches:
                raise MigrationError(
                    "Source and destination row counts differ for: " + ", ".join(mismatches)
                )

        return source_counts
    except MigrationError:
        raise
    except Exception as exc:
        detail = _safe_error_detail(exc, (source_engine.url, destination_engine.url))
        # Driver errors can include connection information. Do not propagate or
        # print the provider exception string before sanitizing its detail.
        raise MigrationError(
            f"Migration failed; the destination transaction was rolled back "
            f"({type(exc).__name__}): {detail or 'no additional diagnostic detail'}"
        ) from None


def migrate_from_environment(source_path: Path) -> dict[str, int]:
    """Run with MIGRATION_DATABASE_URL, keeping source SQLite strictly read-only."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    migration_url = os.environ.get("MIGRATION_DATABASE_URL", "").strip()
    if not migration_url:
        raise MigrationError("Set MIGRATION_DATABASE_URL before running the migration.")
    if not source_path.is_file():
        raise MigrationError("The source SQLite database file does not exist.")

    normalized_url = normalize_database_url(migration_url)
    if not normalized_url.startswith("postgresql+"):
        raise MigrationError("MIGRATION_DATABASE_URL must use a PostgreSQL URL.")

    source_url = URL.create(
        "sqlite+pysqlite",
        database=f"file:{source_path.resolve()}?mode=ro",
        query={"uri": "true"},
    )
    source_engine = None
    try:
        source_engine = create_engine(source_url)
        destination_engine = create_engine(
            normalized_url,
            **_engine_options(normalized_url),
        )
    except Exception as exc:
        if source_engine is not None:
            source_engine.dispose()
        detail = _safe_error_detail(exc, (normalized_url,))
        raise MigrationError(
            f"Could not configure database connections ({type(exc).__name__}); "
            f"no migration was run: {detail or 'no additional diagnostic detail'}"
        ) from None
    # Guard explicitly against accidental engine configuration changes that
    # might keep connections alive in this one-shot process.
    if destination_engine.dialect.name == "postgresql" and not isinstance(destination_engine.pool, NullPool):
        source_engine.dispose()
        destination_engine.dispose()
        raise MigrationError("PostgreSQL migration connections must use NullPool.")

    try:
        return migrate_engines(source_engine, destination_engine)
    finally:
        source_engine.dispose()
        destination_engine.dispose()
