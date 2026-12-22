"""Testes de conflito de slug, upsert, remoção e atomicidade (T036)."""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, func, select

from importer import persist
from importer.cli import main
from importer.mapping import MappedExercise
from models import Problem, TestCase

FIXTURES_ROOT = Path(__file__).parent / "fixtures" / "exercism"
FIXTURES = FIXTURES_ROOT / "exercises"


def _source_with(tmp_path: Path, *slugs: str) -> Path:
    root = tmp_path / "exercism"
    exercises = root / "exercises"
    exercises.mkdir(parents=True)
    for slug in slugs:
        shutil.copytree(FIXTURES / slug, exercises / slug)
    return root


def _run(argv: list[str], caplog=None) -> int:
    if caplog is None:
        return main(argv)
    with caplog.at_level(logging.INFO):
        return main(argv)


def _result_lines(caplog) -> list[str]:
    return [record.message for record in caplog.records if "resultado=" in record.message]


def test_manual_and_seed_slug_conflicts_are_skipped_without_writes(
    db_engine, tmp_path: Path, caplog
) -> None:
    root = _source_with(tmp_path, "leap")
    shutil.copytree(root / "exercises" / "leap", root / "exercises" / "soma-de-dois-numeros")
    shutil.copytree(root / "exercises" / "leap", root / "exercises" / "outro-manual")

    with Session(db_engine) as session:
        seed = Problem(
            slug="soma-de-dois-numeros",
            title="Soma de Dois Números",
            description="Enunciado do seed",
            difficulty="facil",
            source=None,
        )
        session.add(seed)
        session.flush()
        session.add(
            TestCase(
                problem_id=seed.id,
                stdin='{"a":1}',
                expected_output="2",
                is_public=True,
            )
        )
        other = Problem(
            slug="outro-manual",
            title="Outro Manual",
            description="Enunciado manual",
            difficulty="dificil",
            source="inesperado",
        )
        session.add(other)
        session.commit()
        before = [
            (p.slug, p.title, p.description, p.difficulty, p.source)
            for p in session.exec(select(Problem).order_by(Problem.slug)).all()
        ]
        cases_before = session.exec(select(func.count(TestCase.id))).one()

    exit_code = _run(
        [
            "--exercise",
            "soma-de-dois-numeros",
            "--exercise",
            "outro-manual",
            "--source-dir",
            str(root),
        ],
        caplog,
    )

    assert exit_code == 0
    lines = _result_lines(caplog)
    assert len(lines) == 2
    assert all("resultado=skipped motivo=conflito de slug com problema manual" in line for line in lines)
    with Session(db_engine) as session:
        after = [
            (p.slug, p.title, p.description, p.difficulty, p.source)
            for p in session.exec(select(Problem).order_by(Problem.slug)).all()
        ]
        assert after == before
        assert session.exec(select(func.count(TestCase.id))).one() == cases_before


def test_upsert_updates_in_place_inserts_new_removes_obsolete_and_keeps_manual(
    db_engine, tmp_path: Path, caplog
) -> None:
    root = _source_with(tmp_path, "expected-null")
    canonical_path = root / "exercises" / "expected-null" / "canonical-data.json"

    assert _run(
        ["--exercise", "expected-null", "--source-dir", str(root)], caplog
    ) == 0
    with Session(db_engine) as session:
        problem = session.exec(
            select(Problem).where(Problem.slug == "expected-null")
        ).one()
        original_id = problem.id
        session.add(
            TestCase(
                problem_id=problem.id,
                stdin="{}",
                expected_output="manual",
                is_public=True,
            )
        )
        session.commit()

    payload = json.loads(canonical_path.read_text(encoding="utf-8"))
    payload["cases"] = [
        {
            "uuid": "en-1",
            "description": "retorna nulo atualizado",
            "input": {"value": None},
            "expected": 99,
        },
        {
            "uuid": "en-3",
            "description": "novo caso",
            "input": {"value": 3},
            "expected": 3,
        },
    ]
    canonical_path.write_text(json.dumps(payload), encoding="utf-8")

    caplog.clear()
    assert _run(
        ["--exercise", "expected-null", "--source-dir", str(root)], caplog
    ) == 0
    assert len(_result_lines(caplog)) == 1
    assert "resultado=updated" in caplog.text
    assert "casos_criados=1 casos_atualizados=1 casos_removidos=1" in caplog.text

    with Session(db_engine) as session:
        problem = session.exec(
            select(Problem).where(Problem.slug == "expected-null")
        ).one()
        assert problem.id == original_id
        assert problem.source == "exercism"
        cases = session.exec(
            select(TestCase).where(TestCase.problem_id == problem.id)
        ).all()
    by_uuid = {case.source_uuid: case for case in cases if case.source_uuid}
    manuals = [case for case in cases if case.source_uuid is None]
    assert set(by_uuid) == {"en-1", "en-3"}
    assert by_uuid["en-1"].expected_output == "99"
    assert by_uuid["en-1"].context_description == "retorna nulo atualizado"
    assert by_uuid["en-3"].expected_output == "3"
    assert len(manuals) == 1
    assert manuals[0].stdin == "{}"
    assert manuals[0].expected_output == "manual"


def test_mid_transaction_failure_rolls_back_only_affected_exercise(
    db_engine, tmp_path: Path, caplog, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _source_with(tmp_path, "leap", "expected-null")
    assert _run(["--exercise", "leap", "--source-dir", str(root)]) == 0
    original = persist._persist_in_transaction

    def failing(session, mapped: MappedExercise):
        outcome = original(session, mapped)
        if mapped.slug == "expected-null":
            session.flush()
            raise SQLAlchemyError("falha simulada no meio da transação")
        return outcome

    monkeypatch.setattr(persist, "_persist_in_transaction", failing)
    exit_code = _run(
        [
            "--exercise",
            "expected-null",
            "--exercise",
            "leap",
            "--source-dir",
            str(root),
        ],
        caplog,
    )

    assert exit_code == 1
    lines = _result_lines(caplog)
    assert len(lines) == 2
    assert "slug=expected-null resultado=failed" in lines[0]
    assert "slug=leap resultado=updated casos_criados=0 casos_atualizados=9" in lines[1]
    with Session(db_engine) as session:
        assert session.exec(select(func.count(Problem.id))).one() == 1
        assert session.exec(select(func.count(TestCase.id))).one() == 9
        problem = session.exec(select(Problem).where(Problem.slug == "leap")).one()
        assert problem.source == "exercism"


def test_result_logs_never_expose_case_data_or_descriptions(
    db_engine, tmp_path: Path, caplog
) -> None:
    root = _source_with(tmp_path, "leap", "expected-error")

    assert _run(
        ["--exercise", "leap", "--exercise", "expected-error", "--source-dir", str(root)],
        caplog,
    ) == 0

    lines = _result_lines(caplog)
    assert len(lines) == 2
    assert all("resultado=imported" in line for line in lines)
    for slug in ("leap", "expected-error"):
        canonical = json.loads(
            (root / "exercises" / slug / "canonical-data.json").read_text(
                encoding="utf-8"
            )
        )
        for case in canonical["cases"]:
            assert case["uuid"] not in caplog.text
            assert case["description"] not in caplog.text
            serialized_input = json.dumps(
                case["input"], sort_keys=True, separators=(",", ":")
            )
            serialized_expected = json.dumps(
                case["expected"], sort_keys=True, separators=(",", ":")
            )
            if len(serialized_input) > 2:
                assert serialized_input not in caplog.text
            if len(serialized_expected) > 2:
                assert serialized_expected not in caplog.text
        original = (root / "exercises" / slug / "description.md").read_text(
            encoding="utf-8"
        )
        assert "Given a year" not in caplog.text
        assert original.splitlines()[0] not in caplog.text


def test_double_run_keeps_counts_identical(db_engine, tmp_path: Path, caplog) -> None:
    root = _source_with(tmp_path, "expected-null")
    argv = ["--exercise", "expected-null", "--source-dir", str(root)]

    assert _run(argv) == 0
    with Session(db_engine) as session:
        first_problems = session.exec(select(func.count(Problem.id))).one()
        first_cases = session.exec(select(func.count(TestCase.id))).one()

    caplog.clear()
    assert _run(argv, caplog) == 0
    assert "casos_criados=0 casos_atualizados=2 casos_removidos=0" in caplog.text
    with Session(db_engine) as session:
        assert session.exec(select(func.count(Problem.id))).one() == first_problems
        assert session.exec(select(func.count(TestCase.id))).one() == first_cases
