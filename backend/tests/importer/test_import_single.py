"""Testes de integração da importação de um exercício (T013)."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlmodel import Session, func, select

from importer import cli
from importer.cli import main
from importer.mapping import MappedCase, MappedExercise
from models import Problem, TestCase

FIXTURES = Path(__file__).parent / "fixtures" / "exercism" / "exercises"
SOURCE_DIR = FIXTURES.parent


def _run(slug: str, caplog=None, level: int = logging.INFO) -> int:
    argv = ["--exercise", slug, "--source-dir", str(SOURCE_DIR)]
    if caplog is None:
        return main(argv)
    with caplog.at_level(level):
        return main(argv)


def _cases(db_engine, problem_id: int) -> list[TestCase]:
    with Session(db_engine) as session:
        return list(
            session.exec(
                select(TestCase)
                .where(TestCase.problem_id == problem_id)
                .order_by(TestCase.id)
            ).all()
        )


def test_import_leap_creates_problem_and_canonical_cases(db_engine, caplog) -> None:
    exit_code = _run("leap", caplog)

    assert exit_code == 0
    with Session(db_engine) as session:
        problems = session.exec(select(Problem)).all()
        assert len(problems) == 1
        problem = problems[0]
        assert problem.slug == "leap"
        assert problem.title == "Leap"
        assert problem.difficulty == "medio"
        assert problem.source == "exercism"
        expected_description = (
            FIXTURES / "leap" / "description.md"
        ).read_text(encoding="utf-8")
        assert problem.description.startswith("## Entrada e Saída (SandCode)\n")
        assert problem.description.endswith("\n\n---\n\n" + expected_description)
        problem_id = problem.id

    cases = _cases(db_engine, problem_id)
    assert len(cases) == 9
    assert [(c.stdin, c.expected_output) for c in cases[:3]] == [
        ('{"year":2015}', "false"),
        ('{"year":1970}', "false"),
        ('{"year":1996}', "true"),
    ]
    assert all(c.source_uuid for c in cases)
    assert all(c.context_description for c in cases)
    assert [c.is_public for c in cases] == [True] * 3 + [False] * 6
    assert "slug=leap resultado=imported" in caplog.text
    assert "casos_criados=9" in caplog.text
    assert "importação concluída:" in caplog.text
    assert "year not divisible by 4" not in caplog.text


def test_import_nested_and_expected_null_and_expected_error(db_engine) -> None:
    assert _run("nested-cases") == 0
    assert _run("expected-null") == 0
    assert _run("expected-error") == 0

    with Session(db_engine) as session:
        problems = {
            problem.slug: problem.id
            for problem in session.exec(select(Problem)).all()
        }
        assert set(problems) == {"nested-cases", "expected-null", "expected-error"}

        nested = session.exec(
            select(TestCase).where(TestCase.problem_id == problems["nested-cases"])
        ).all()
        assert len(nested) == 5
        assert {
            c.context_description for c in nested
        } == {
            "grupo externo > grupo intermediário > primeiro caso",
            "grupo externo > grupo intermediário > segundo caso",
            "grupo externo > caso direto",
            "sem descrição no grupo",
            "caso raiz",
        }

        null_cases = session.exec(
            select(TestCase).where(TestCase.problem_id == problems["expected-null"])
        ).all()
        assert {c.source_uuid: c.expected_output for c in null_cases} == {
            "en-1": "null",
            "en-2": "1",
        }

        error_cases = session.exec(
            select(TestCase).where(TestCase.problem_id == problems["expected-error"])
        ).all()
        assert {c.source_uuid for c in error_cases} == {
            "ee-1",
            "ee-3",
            "ee-4",
            "ee-5",
        }
        by_uuid = {c.source_uuid: c for c in error_cases}
        assert by_uuid["ee-4"].expected_output == '{"code":200,"error":"none"}'


def test_malformed_exercises_produce_no_partial_writes(
    db_engine, caplog
) -> None:
    for slug in ("malformed-json", "malformed-structure", "duplicate-uuid"):
        exit_code = _run(slug, caplog)
        assert exit_code == 1
        assert f"slug={slug} resultado=failed" in caplog.text

    with Session(db_engine) as session:
        assert session.exec(select(func.count(Problem.id))).one() == 0
        assert session.exec(select(func.count(TestCase.id))).one() == 0


def test_second_run_keeps_counts_idempotent(db_engine, caplog) -> None:
    assert _run("leap") == 0
    with Session(db_engine) as session:
        assert session.exec(select(func.count(TestCase.id))).one() == 9

    caplog.clear()
    assert _run("leap", caplog) == 0
    with Session(db_engine) as session:
        assert session.exec(select(func.count(Problem.id))).one() == 1
        assert session.exec(select(func.count(TestCase.id))).one() == 9

    assert "slug=leap resultado=updated" in caplog.text
    assert "casos_criados=0" in caplog.text
    assert "importação concluída:" in caplog.text


def test_mid_transaction_failure_rolls_back_everything(
    db_engine, caplog, monkeypatch
) -> None:
    duplicated = MappedExercise(
        slug="leap",
        title="Leap",
        difficulty="medio",
        description="Enunciado",
        cases=[
            MappedCase("dup", "{}", "1", False, "Caso 1"),
            MappedCase("dup", "{}", "2", False, "Caso 2"),
        ],
    )
    monkeypatch.setattr(cli, "map_exercise", lambda *_args, **_kwargs: duplicated)

    with caplog.at_level(logging.INFO):
        exit_code = _run("leap")

    assert exit_code == 1
    assert "slug=leap resultado=failed" in caplog.text
    with Session(db_engine) as session:
        assert session.exec(select(func.count(Problem.id))).one() == 0
        assert session.exec(select(func.count(TestCase.id))).one() == 0
