from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.database import _engine_options, _engine_url


def test_default_database_url_remains_local_sqlite():
    assert Settings.model_fields["database_url"].default == "sqlite:///./hisabvani.db"


def test_sqlite_url_keeps_sqlite_thread_configuration():
    options = _engine_options("sqlite:////data/hisabvani.db")
    assert options == {"connect_args": {"check_same_thread": False}}


def test_supabase_transaction_pooler_url_uses_psycopg_and_disables_prepared_statements(monkeypatch):
    pooler_url = "postgresql://user:encoded%40pass@aws-0-region.pooler.supabase.com:6543/postgres?sslmode=require&pgbouncer=true"
    monkeypatch.setattr("app.database.get_settings", lambda: type("Settings", (), {"database_url": pooler_url})())

    normalized = _engine_url()
    parsed = make_url(normalized)
    options = _engine_options(normalized)

    assert parsed.drivername == "postgresql+psycopg"
    assert parsed.host == "aws-0-region.pooler.supabase.com"
    assert parsed.port == 6543
    assert parsed.password == "encoded@pass"
    assert parsed.query["sslmode"] == "require"
    assert parsed.query["pgbouncer"] == "true"
    assert options["poolclass"] is NullPool
    assert options["connect_args"] == {"prepare_threshold": None}


def test_legacy_postgres_url_is_normalized_to_psycopg(monkeypatch):
    monkeypatch.setattr(
        "app.database.get_settings",
        lambda: type("Settings", (), {"database_url": "postgres://user:pass@db.example.com/app"})(),
    )
    assert _engine_url() == "postgresql+psycopg://user:pass@db.example.com/app"
