"""Testes de migração idempotente e compatibilidade com banco legado."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import UniqueConstraint
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, create_engine, select

import database
from models import Problem, TestCase


LEGACY_SCHEMA = """
CREATE TABLE problem (
    id INTEGER NOT NULL,
    slug VARCHAR NOT NULL,
    title VARCHAR NOT NULL,
    description VARCHAR NOT NULL,
    difficulty VARCHAR NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ix_problem_slug UNIQUE (slug)
);
CREATE TABLE testcase (
    id INTEGER NOT NULL,
    problem_id INTEGER NOT NULL,
    stdin VARCHAR NOT NULL DEFAULT '',
    expected_output VARCHAR NOT NULL,
    is_public BOOLEAN NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    CONSTRAINT fk_testcase_problem_id FOREIGN KEY(problem_id) REFERENCES problem (id)
);
CREATE TABLE submission (
    id INTEGER NOT NULL,
    problem_id INTEGER NOT NULL,
    code VARCHAR NOT NULL,
    passed_count INTEGER NOT NULL,
    total_count INTEGER NOT NULL,
    all_passed BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL,
    time_ms INTEGER,
    memory_mb FLOAT,
    status VARCHAR,
    PRIMARY KEY (id),
    CONSTRAINT fk_submission_problem_id FOREIGN KEY(problem_id) REFERENCES problem (id)
);
"""


def _create_legacy_engine(tmp_path: Path):
    db_path = tmp_path / "legado.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    with engine.begin() as connection:
        for statement in LEGACY_SCHEMA.strip().split(";"):
            if statement.strip():
                connection.exec_driver_sql(statement)
        connection.exec_driver_sql(
            "INSERT INTO problem (id, slug, title, description, difficulty) "
            "VALUES (1, 'soma-de-dois-numeros', 'Soma de Dois Números', "
            "'Enunciado legado', 'facil')"
        )
        connection.exec_driver_sql(
            "INSERT INTO testcase (id, problem_id, stdin, expected_output, is_public) "
            "VALUES (1, 1, '{\"a\":1}', '2', 1), (2, 1, '{\"a\":2}', '3', 0)"
        )
    return engine


def _columns(engine, table_name: str) -> dict[str, dict]:
    with engine.connect() as connection:
        rows = connection.exec_driver_sql(
            f"PRAGMA table_info({table_name})"
        ).fetchall()
    return {
        row[1]: {
            "type": row[2],
            "notnull": row[3],
            "dflt_value": row[4],
        }
        for row in rows
    }


def _unique_indexes(engine, table_name: str) -> dict[str, list[str]]:
    with engine.connect() as connection:
        indexes = connection.exec_driver_sql(
            f"PRAGMA index_list({table_name})"
        ).fetchall()
        result: dict[str, list[str]] = {}
        for index in indexes:
            if index[2] != 1:
                continue
            columns = connection.exec_driver_sql(
                f"PRAGMA index_info({index[1]})"
            ).fetchall()
            result[index[1]] = [column[2] for column in columns]
    return result


def test_model_fields_and_unique_constraint_defined() -> None:
    problem_columns = Problem.__table__.c
    testcase_columns = TestCase.__table__.c

    assert "source" in problem_columns
    assert problem_columns["source"].nullable is True
    assert "source_uuid" in testcase_columns
    assert testcase_columns["source_uuid"].nullable is True
    assert "context_description" in testcase_columns
    assert testcase_columns["context_description"].nullable is True

    constraints = [
        item
        for item in TestCase.__table_args__
        if isinstance(item, UniqueConstraint)
        and item.name == "uq_testcase_problem_source_uuid"
    ]
    assert len(constraints) == 1
    assert set(constraints[0]._pending_colargs) == {"problem_id", "source_uuid"}


def test_legacy_database_migrates_idempotently_without_changing_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    legacy_engine = _create_legacy_engine(tmp_path)
    monkeypatch.setattr(database, "engine", legacy_engine)
    try:
        database.create_db_and_tables()
        database.create_db_and_tables()

        problem_info = _columns(legacy_engine, "problem")
        testcase_info = _columns(legacy_engine, "testcase")
        for column in ("source",):
            assert column in problem_info
            assert problem_info[column]["type"].upper() == "TEXT"
            assert problem_info[column]["notnull"] == 0
            assert problem_info[column]["dflt_value"] is None
        for column in ("source_uuid", "context_description"):
            assert column in testcase_info
            assert testcase_info[column]["type"].upper() == "TEXT"
            assert testcase_info[column]["notnull"] == 0
            assert testcase_info[column]["dflt_value"] is None

        assert _unique_indexes(legacy_engine, "testcase")[
            "uq_testcase_problem_source_uuid"
        ] == ["problem_id", "source_uuid"]

        with Session(legacy_engine) as session:
            problem = session.exec(
                select(Problem).where(Problem.slug == "soma-de-dois-numeros")
            ).one()
            assert problem.id == 1
            assert problem.title == "Soma de Dois Números"
            assert problem.description == "Enunciado legado"
            assert problem.difficulty == "facil"
            assert problem.source is None

            cases = session.exec(select(TestCase).order_by(TestCase.id)).all()
            assert [(c.stdin, c.expected_output, c.is_public) for c in cases] == [
                ('{"a":1}', "2", True),
                ('{"a":2}', "3", False),
            ]
            assert all(c.source_uuid is None for c in cases)
            assert all(c.context_description is None for c in cases)
    finally:
        legacy_engine.dispose()


def test_unique_index_allows_multiple_null_uuids_and_rejects_duplicates(
    db_engine,
) -> None:
    with Session(db_engine) as session:
        problem = Problem(
            slug="importado",
            title="Importado",
            description="Enunciado",
            difficulty="medio",
            source="exercism",
        )
        session.add(problem)
        session.commit()
        session.refresh(problem)

        # Casos manuais (source_uuid IS NULL) coexistem no mesmo problema.
        session.add(
            TestCase(
                problem_id=problem.id,
                stdin="{}",
                expected_output="1",
                is_public=True,
            )
        )
        session.add(
            TestCase(
                problem_id=problem.id,
                stdin="{}",
                expected_output="2",
                is_public=False,
            )
        )
        session.add(
            TestCase(
                problem_id=problem.id,
                source_uuid="uuid-1",
                stdin="{}",
                expected_output="3",
                is_public=True,
                context_description="Caso 1",
            )
        )
        session.commit()

        session.add(
            TestCase(
                problem_id=problem.id,
                source_uuid="uuid-1",
                stdin="{}",
                expected_output="4",
                is_public=False,
                context_description="Duplicado",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_create_db_and_tables_is_noop_on_fresh_database(db_engine) -> None:
    database.create_db_and_tables()
    database.create_db_and_tables()

    assert "source" in _columns(db_engine, "problem")
    assert _unique_indexes(db_engine, "testcase")[
        "uq_testcase_problem_source_uuid"
    ] == ["problem_id", "source_uuid"]
