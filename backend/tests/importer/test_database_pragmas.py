"""Testes de configuração de concorrência SQLite (WAL e busy_timeout)."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlmodel import create_engine

import database


def test_file_engine_uses_wal(db_engine) -> None:
    with db_engine.connect() as connection:
        mode = connection.exec_driver_sql("PRAGMA journal_mode").scalar()

    assert str(mode).lower() == "wal"


def test_configure_sqlite_engine_applies_busy_timeout_on_new_connections(
    tmp_path: Path,
) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'timeout.db'}",
        connect_args={"check_same_thread": False},
    )
    try:
        database.configure_sqlite_engine(engine, busy_timeout_ms=1234)
        # Registrar duas vezes é idempotente (sem listeners duplicados).
        database.configure_sqlite_engine(engine, busy_timeout_ms=1234)

        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar() == 1234
        engine.dispose()
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar() == 1234
    finally:
        engine.dispose()


def test_global_engine_is_configured_with_default_busy_timeout() -> None:
    listener = database._BUSY_TIMEOUT_LISTENERS.get(database.engine)
    assert listener is not None
    assert event.contains(database.engine, "connect", listener)
    with database.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000


def test_wal_unavailable_logs_warning_and_continues(
    monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    memory_engine = create_engine("sqlite:///:memory:")
    monkeypatch.setattr(database, "engine", memory_engine)
    try:
        with caplog.at_level(logging.WARNING):
            database.create_db_and_tables()

        with memory_engine.connect() as connection:
            mode = connection.exec_driver_sql("PRAGMA journal_mode").scalar()
            assert str(mode).lower() != "wal"
        assert "WAL" in caplog.text
    finally:
        memory_engine.dispose()
