"""Testes de CLI em lote e resiliência a fontes incompletas (T032)."""

from __future__ import annotations

import logging
import shutil
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from sqlmodel import Session, func, select

from importer.cli import main
from models import Problem, TestCase

FIXTURES = Path(__file__).parent / "fixtures" / "exercism" / "exercises"


def _source_with(tmp_path: Path, *slugs: str) -> Path:
    root = tmp_path / "exercism"
    exercises = root / "exercises"
    exercises.mkdir(parents=True)
    for slug in slugs:
        shutil.copytree(FIXTURES / slug, exercises / slug)
    return root


def _counts(db_engine) -> tuple[int, int]:
    with Session(db_engine) as session:
        return (
            session.exec(select(func.count(Problem.id))).one(),
            session.exec(select(func.count(TestCase.id))).one(),
        )


def _run(argv: list[str], caplog=None) -> int:
    if caplog is None:
        return main(argv)
    with caplog.at_level(logging.INFO):
        return main(argv)


def test_all_with_valid_and_missing_canonical_is_benign(
    db_engine, tmp_path: Path, caplog
) -> None:
    root = _source_with(tmp_path, "leap", "expected-null", "no-canonical-data")

    exit_code = _run(["--all", "--source-dir", str(root)], caplog)

    assert exit_code == 0
    assert "slug=leap resultado=imported" in caplog.text
    assert "slug=expected-null resultado=imported" in caplog.text
    assert (
        "slug=no-canonical-data resultado=skipped motivo=sem canonical-data.json"
        in caplog.text
    )
    assert "ignorados=1 falhas=0" in caplog.text
    assert _counts(db_engine) == (2, 11)  # leap: 9 + expected-null: 2


def test_all_continues_after_malformed_exercises(
    db_engine, tmp_path: Path, caplog
) -> None:
    root = _source_with(
        tmp_path,
        "leap",
        "no-canonical-data",
        "malformed-json",
        "malformed-structure",
        "duplicate-uuid",
    )

    exit_code = _run(["--all", "--source-dir", str(root)], caplog)

    assert exit_code == 1
    assert "slug=leap resultado=imported" in caplog.text
    assert "slug=no-canonical-data resultado=skipped" in caplog.text
    for slug in ("malformed-json", "malformed-structure", "duplicate-uuid"):
        assert f"slug={slug} resultado=failed" in caplog.text
    assert "exercicios=5 importados=1 atualizados=0 ignorados=1 falhas=3" in caplog.text
    assert _counts(db_engine) == (1, 9)


def test_explicit_exercise_missing_canonical_is_failure(
    db_engine, caplog
) -> None:
    exit_code = _run(
        [
            "--exercise",
            "no-canonical-data",
            "--source-dir",
            str(FIXTURES.parent),
        ],
        caplog,
    )

    assert exit_code == 1
    assert (
        "slug=no-canonical-data resultado=failed motivo=sem canonical-data.json"
        in caplog.text
    )
    assert "falhas=1" in caplog.text
    assert _counts(db_engine) == (0, 0)


def test_repeated_exercise_is_deduplicated(db_engine, caplog) -> None:
    exit_code = _run(
        [
            "--exercise",
            "leap",
            "--exercise",
            "two-fer",
            "--exercise",
            "leap",
            "--source-dir",
            str(FIXTURES.parent),
        ],
        caplog,
    )

    assert exit_code == 0
    assert "exercicios=2 importados=2" in caplog.text
    assert caplog.text.count("slug=leap resultado=") == 1
    assert _counts(db_engine) == (2, 12)


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--all", "--exercise", "leap"],
        ["--exercise"],
        ["--desconhecida"],
    ],
)
def test_usage_errors_return_exit_2(db_engine, argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(argv)
    assert exc_info.value.code == 2
    assert _counts(db_engine) == (0, 0)


def test_invalid_source_dir_returns_exit_1(db_engine, tmp_path: Path, caplog) -> None:
    missing = tmp_path / "inexistente"

    exit_code = _run(["--exercise", "leap", "--source-dir", str(missing)], caplog)

    assert exit_code == 1
    assert "configuração inválida" in caplog.text
    assert _counts(db_engine) == (0, 0)


def test_local_mode_never_calls_urlopen(db_engine, tmp_path: Path) -> None:
    def forbidden(*_args, **_kwargs):
        raise AssertionError("urlopen não deve ser chamado em modo local")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    try:
        exit_code = main(
            ["--exercise", "leap", "--source-dir", str(FIXTURES.parent)]
        )
    finally:
        monkeypatch.undo()

    assert exit_code == 0
    assert _counts(db_engine) == (1, 9)


def test_remote_total_failure_returns_exit_1_without_writes(
    db_engine, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    def offline(_req, timeout=None):
        raise urllib.error.URLError("offline sem detalhes do host")

    monkeypatch.setattr(urllib.request, "urlopen", offline)

    assert _run(["--all"], caplog) == 1
    assert _counts(db_engine) == (0, 0)
    assert "configuração inválida" in caplog.text

    caplog.clear()
    assert _run(["--exercise", "leap"], caplog) == 1
    assert _counts(db_engine) == (0, 0)
    assert "slug=leap resultado=failed" in caplog.text
