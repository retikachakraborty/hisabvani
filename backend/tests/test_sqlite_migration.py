from unittest.mock import Mock

from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError

from app.services.sqlite_migration import (
    _reset_postgres_sequences,
    _safe_error_detail,
    _tables_in_order,
)


def test_sequence_reset_skips_tables_without_serial_sequence():
    connection = Mock()
    connection.scalar.side_effect = [
        "public.shops_id_seq", 14,
        None,
        "public.suppliers_id_seq", None,
        None,
        None,
        None,
        None,
    ]

    _reset_postgres_sequences(connection, _tables_in_order())

    assert connection.scalar.call_count == 9
    assert connection.execute.call_count == 2
    first_params = connection.execute.call_args_list[0].args[1]
    second_params = connection.execute.call_args_list[1].args[1]
    assert first_params == {
        "sequence_name": "public.shops_id_seq",
        "next_value": 14,
        "is_called": True,
    }
    assert second_params == {
        "sequence_name": "public.suppliers_id_seq",
        "next_value": 1,
        "is_called": False,
    }
    assert all("setval" in str(call.args[0]) for call in connection.execute.call_args_list)


def test_error_detail_keeps_driver_message_and_redacts_connection_information():
    url = URL.create(
        "postgresql+psycopg",
        username="postgres.project-ref",
        password="super-secret-password",
        host="aws-0-pooler.supabase.example",
        port=6543,
        database="hisabvani-db",
        query={"sslmode": "require"},
    )
    driver_message = (
        'connection to server at "aws-0-pooler.supabase.example", port 6543 failed; '
        'user="postgres.project-ref" password="super-secret-password" '
        'sslmode=require connection refused; '
        f'url={url.render_as_string(hide_password=False)}'
    )
    error = OperationalError("database operation", {}, RuntimeError(driver_message))

    safe_detail = _safe_error_detail(error, (url,))

    assert "connection refused" in safe_detail
    assert "[DATABASE_URL]" in safe_detail
    for sensitive in (
        "postgres.project-ref",
        "super-secret-password",
        "aws-0-pooler.supabase.example",
        "6543",
        "hisabvani-db",
        "sslmode=require",
    ):
        assert sensitive not in safe_detail
