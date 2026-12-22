"""Testes de concorrência SQLite × API e retry limitado (T037)."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, create_engine, func, select

import database
from importer import cli, persist
from importer.canonical import parse_canonical_data
from importer.mapping import map_exercise
from models import Problem, TestCase
from sandbox.runner import ExecutionResult

SOURCE_DIR = Path(__file__).parent / "fixtures" / "exercism"


def _lock_error(message: str = "database is locked") -> OperationalError:
    return OperationalError("BEGIN", {}, Exception(message))


def test_wal_and_busy_timeout_levels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for busy_ms in (50, 5000):
        engine = create_engine(
            f"sqlite:///{tmp_path / f'busy_{busy_ms}.db'}",
            connect_args={"check_same_thread": False},
        )
        try:
            database.configure_sqlite_engine(engine, busy_timeout_ms=busy_ms)
            monkeypatch.setattr(database, "engine", engine)
            database.create_db_and_tables()
            with engine.connect() as connection:
                mode = connection.exec_driver_sql("PRAGMA journal_mode").scalar()
                timeout = connection.exec_driver_sql("PRAGMA busy_timeout").scalar()
            assert str(mode).lower() == "wal"
            assert timeout == busy_ms
        finally:
            engine.dispose()


def test_import_thread_concurrent_with_api_reads_and_submissions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runner_mock,
) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'concorrencia.db'}",
        connect_args={"check_same_thread": False},
    )
    database.configure_sqlite_engine(engine, busy_timeout_ms=5000)
    monkeypatch.setattr(database, "engine", engine)
    database.create_db_and_tables()
    try:
        assert cli.main(["--exercise", "leap", "--source-dir", str(SOURCE_DIR)]) == 0
        runner_mock.default = ExecutionResult(
            stdout="false\n",
            stderr="",
            exit_code=0,
            timed_out=False,
            time_ms=10,
            memory_mb=16.0,
            status="completed",
        )

        from main import app

        results: list[int] = []
        thread = threading.Thread(
            target=lambda: results.append(
                cli.main(["--exercise", "leap", "--source-dir", str(SOURCE_DIR)])
            )
        )
        thread.start()
        try:
            with TestClient(app) as client:
                for _ in range(20):
                    get_response = client.get("/problems/leap")
                    submit_response = client.post(
                        "/problems/leap/submit", json={"code": "pass"}
                    )
                    assert get_response.status_code == 200
                    assert submit_response.status_code == 200
                    assert "database is locked" not in get_response.text
                    assert "database is locked" not in submit_response.text
        finally:
            thread.join(timeout=30)
        assert not thread.is_alive()
        assert results == [0]

        with Session(engine) as session:
            assert session.exec(select(func.count(Problem.id))).one() == 1
            assert session.exec(select(func.count(TestCase.id))).one() == 9
            cases = session.exec(select(TestCase)).all()
            assert sum(case.is_public for case in cases) == 3
    finally:
        engine.dispose()


def test_persistent_lock_retries_three_times_and_rolls_back(
    db_engine, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    argv = ["--exercise", "expected-null", "--source-dir", str(SOURCE_DIR)]
    assert cli.main(argv) == 0
    with Session(db_engine) as session:
        before = session.exec(select(TestCase).order_by(TestCase.id)).all()
        before_snapshot = [
            (c.source_uuid, c.stdin, c.expected_output, c.is_public) for c in before
        ]

    mapped = map_exercise(
        parse_canonical_data(
            "expected-null",
            (SOURCE_DIR / "exercises" / "expected-null" / "canonical-data.json").read_text(
                encoding="utf-8"
            ),
        )
    )
    original = persist._persist_in_transaction
    attempts: list[int] = []
    sleeps: list[float] = []

    def always_lock(session, exercise):
        attempts.append(1)
        outcome = original(session, exercise)
        raise _lock_error()

    monkeypatch.setattr(persist, "_persist_in_transaction", always_lock)
    monkeypatch.setattr(persist.time, "sleep", lambda seconds: sleeps.append(seconds))

    with pytest.raises(OperationalError):
        persist.persist_exercise(mapped, db_engine)
    assert len(attempts) == 3
    assert sleeps == [0.1, 0.2]
    with Session(db_engine) as session:
        after = session.exec(select(TestCase).order_by(TestCase.id)).all()
        assert [
            (c.source_uuid, c.stdin, c.expected_output, c.is_public) for c in after
        ] == before_snapshot

    def cli_lock(*_args, **_kwargs):
        raise _lock_error()

    monkeypatch.setattr(cli, "persist_exercise", cli_lock)
    with caplog.at_level(logging.INFO):
        exit_code = cli.main(argv)
    assert exit_code == 1
    assert "slug=expected-null resultado=failed motivo=banco indisponível após retentativas" in caplog.text
    with Session(db_engine) as session:
        after = session.exec(select(TestCase).order_by(TestCase.id)).all()
        assert [
            (c.source_uuid, c.stdin, c.expected_output, c.is_public) for c in after
        ] == before_snapshot


def test_non_lock_operational_error_is_not_retried(
    db_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    mapped = map_exercise(
        parse_canonical_data(
            "expected-null",
            (SOURCE_DIR / "exercises" / "expected-null" / "canonical-data.json").read_text(
                encoding="utf-8"
            ),
        )
    )
    attempts: list[int] = []
    sleeps: list[float] = []

    def broken(_session, _exercise):
        attempts.append(1)
        raise _lock_error("no such table: testcase")

    monkeypatch.setattr(persist, "_persist_in_transaction", broken)
    monkeypatch.setattr(persist.time, "sleep", lambda seconds: sleeps.append(seconds))

    with pytest.raises(OperationalError):
        persist.persist_exercise(mapped, db_engine)
    assert len(attempts) == 1
    assert sleeps == []


def test_transient_lock_recovers_within_retry_budget(
    db_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    mapped = map_exercise(
        parse_canonical_data(
            "expected-null",
            (SOURCE_DIR / "exercises" / "expected-null" / "canonical-data.json").read_text(
                encoding="utf-8"
            ),
        )
    )
    original = persist._persist_in_transaction
    attempts: list[int] = []
    sleeps: list[float] = []

    def transient_lock(session, exercise):
        attempts.append(1)
        if len(attempts) < 3:
            raise _lock_error()
        return original(session, exercise)

    monkeypatch.setattr(persist, "_persist_in_transaction", transient_lock)
    monkeypatch.setattr(persist.time, "sleep", lambda seconds: sleeps.append(seconds))

    outcome = persist.persist_exercise(mapped, db_engine)

    assert outcome.result == "imported"
    assert outcome.created == 2
    assert len(attempts) == 3
    assert sleeps == [0.1, 0.2]
    with Session(db_engine) as session:
        assert session.exec(select(func.count(TestCase.id))).one() == 2
