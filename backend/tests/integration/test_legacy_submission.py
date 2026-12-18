"""Integration tests for legacy Submission compatibility and migration (US4)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from sqlmodel import Session, create_engine

import database
from models import Submission

NEW_COLUMNS = ("time_ms", "memory_mb", "status")


def _create_legacy_database(db_path: Path) -> None:
    """Cria o schema antigo de `submission` (sem colunas de métricas)."""
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE submission (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                problem_id INTEGER NOT NULL,
                code TEXT NOT NULL,
                passed_count INTEGER NOT NULL,
                total_count INTEGER NOT NULL,
                all_passed BOOLEAN NOT NULL,
                created_at DATETIME NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO submission (
                id, problem_id, code, passed_count, total_count,
                all_passed, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                1,
                42,
                "print('legado')",
                1,
                2,
                False,
                "2025-01-02 03:04:05",
            ),
        )
        connection.commit()


def _submission_columns(db_path: Path) -> dict[str, dict[str, object]]:
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute("PRAGMA table_info(submission)").fetchall()
    return {
        row[1]: {
            "type": row[2],
            "notnull": row[3],
            "default": row[4],
            "pk": row[5],
        }
        for row in rows
    }


def _legacy_row(db_path: Path) -> tuple:
    with sqlite3.connect(db_path) as connection:
        return connection.execute(
            """
            SELECT id, problem_id, code, passed_count, total_count,
                   all_passed, created_at, time_ms, memory_mb, status
            FROM submission
            WHERE id = 1
            """
        ).fetchone()


def test_legacy_submission_migration_is_idempotent_and_preserves_data(
    tmp_path: Path, monkeypatch
):
    db_path = tmp_path / "legacy.db"
    _create_legacy_database(db_path)

    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    monkeypatch.setattr(database, "engine", engine)

    try:
        before = _submission_columns(db_path)
        assert all(column not in before for column in NEW_COLUMNS)

        database.create_db_and_tables()
        columns_after_first = _submission_columns(db_path)
        row_after_first = _legacy_row(db_path)

        # Idempotent: running initialization/migration again is a no-op.
        database.create_db_and_tables()
        database._migrate_submission_columns()
        columns_after_second = _submission_columns(db_path)
        row_after_second = _legacy_row(db_path)

        assert columns_after_first == columns_after_second
        assert row_after_first == row_after_second

        for column in NEW_COLUMNS:
            assert column in columns_after_second
            # As colunas novas são anuláveis e sem default.
            assert columns_after_second[column]["notnull"] == 0
            assert columns_after_second[column]["default"] is None

        assert row_after_second[:7] == (
            1,
            42,
            "print('legado')",
            1,
            2,
            0,
            "2025-01-02 03:04:05",
        )
        assert row_after_second[7:] == (None, None, None)

        with Session(engine) as session:
            stored = session.get(Submission, 1)
            assert stored is not None
            assert stored.time_ms is None
            assert stored.memory_mb is None
            assert stored.status is None

            data = stored.model_dump()
            assert "time_ms" in data
            assert "memory_mb" in data
            assert "status" in data
            assert data["time_ms"] is None
            assert data["memory_mb"] is None
            assert data["status"] is None

            serialized = json.loads(stored.model_dump_json())
            assert serialized["time_ms"] is None
            assert serialized["memory_mb"] is None
            assert serialized["status"] is None
    finally:
        engine.dispose()
