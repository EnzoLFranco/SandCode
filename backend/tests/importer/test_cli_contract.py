"""Testes de contrato da CLI (`contracts/cli.md`, T041)."""

from __future__ import annotations

import logging
import re
import shutil
import urllib.request
from pathlib import Path

import pytest
from sqlmodel import Session, func, select

from importer.cli import main
from models import Problem, TestCase

FIXTURES = Path(__file__).parent / "fixtures" / "exercism" / "exercises"
SUMMARY_KEYS = (
    "exercicios",
    "importados",
    "atualizados",
    "ignorados",
    "falhas",
    "casos_criados",
    "casos_atualizados",
    "casos_removidos",
    "erros_esperados_excluidos",
)


def _source_with(tmp_path: Path, *slugs: str) -> Path:
    root = tmp_path / "exercism"
    exercises = root / "exercises"
    exercises.mkdir(parents=True)
    for slug in slugs:
        shutil.copytree(FIXTURES / slug, exercises / slug)
    return root


def _result_records(caplog) -> list[logging.LogRecord]:
    return [record for record in caplog.records if "resultado=" in record.message]


def _summary_records(caplog) -> list[logging.LogRecord]:
    return [
        record for record in caplog.records if "importação concluída:" in record.message
    ]


def test_help_and_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*_args, **_kwargs):
        raise AssertionError("urlopen não deve ser chamado em --help")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--all", "--exercise", "leap"],
        ["--exercise"],
        ["--flag-desconhecida"],
        ["--source-dir", "x"],
    ],
)
def test_usage_errors_return_exit_2(db_engine, argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(argv)
    assert exc_info.value.code == 2


def test_one_result_line_per_exercise_with_stable_keys(
    db_engine, tmp_path: Path, caplog, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*_args, **_kwargs):
        raise AssertionError("urlopen não deve ser chamado em modo local")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    root = _source_with(
        tmp_path,
        "leap",
        "two-fer",
        "missing-description",
        "singleton-case",
        "malformed-json",
        "no-canonical-data",
    )
    argv = [
        "--exercise",
        "leap",
        "--exercise",
        "two-fer",
        "--exercise",
        "missing-description",
        "--exercise",
        "singleton-case",
        "--exercise",
        "malformed-json",
        "--source-dir",
        str(root),
    ]
    with caplog.at_level(logging.INFO):
        exit_code = main(argv)

    assert exit_code == 1
    records = _result_records(caplog)
    assert len(records) == 5
    assert [record.levelname for record in records] == [
        "INFO",
        "INFO",
        "INFO",
        "WARNING",
        "ERROR",
    ]
    assert "resultado=imported" in records[0].message
    assert "slug=two-fer resultado=imported" in records[1].message
    assert "resultado=imported" in records[2].message
    assert (
        "slug=singleton-case resultado=skipped motivo=menos de 2 casos importáveis"
        in records[3].message
    )
    assert (
        "slug=malformed-json resultado=failed motivo=canonical-data.json inválido"
        in records[4].message
    )
    for record in records:
        assert all(
            key in record.message
            for key in (
                "slug=",
                "resultado=",
                "casos_criados=",
                "casos_atualizados=",
                "casos_removidos=",
                "erros_esperados_excluidos=",
            )
        )
        if "resultado=skipped" in record.message or "resultado=failed" in record.message:
            assert "motivo=" in record.message
    assert any(
        record.levelname == "WARNING"
        and "description.md ausente: slug=missing-description" in record.message
        for record in caplog.records
    )

    summaries = _summary_records(caplog)
    assert len(summaries) == 1
    assert summaries[0].levelname == "INFO"
    for key in SUMMARY_KEYS:
        assert f"{key}=" in summaries[0].message
    assert "exercicios=5 importados=3 atualizados=0 ignorados=1 falhas=1" in (
        summaries[0].message
    )


def test_logs_never_expose_case_data_or_description_md(
    db_engine, tmp_path: Path, caplog
) -> None:
    root = _source_with(tmp_path, "leap", "two-fer", "expected-error", "missing-description")
    with caplog.at_level(logging.DEBUG):
        exit_code = main(
            [
                "--exercise",
                "leap",
                "--exercise",
                "two-fer",
                "--exercise",
                "expected-error",
                "--exercise",
                "missing-description",
                "--source-dir",
                str(root),
            ]
        )
    assert exit_code == 0
    text = caplog.text
    for slug in ("leap", "two-fer", "expected-error"):
        raw = (root / "exercises" / slug / "canonical-data.json").read_text(
            encoding="utf-8"
        )
        import json

        data = json.loads(raw)
        for case in data["cases"]:
            assert case["uuid"] not in text
            assert case["description"] not in text
            serialized_input = json.dumps(
                case["input"], sort_keys=True, separators=(",", ":")
            )
            serialized_expected = json.dumps(
                case["expected"], sort_keys=True, separators=(",", ":")
            )
            if len(serialized_input) > 2:
                assert serialized_input not in text
            if len(serialized_expected) > 2:
                assert serialized_expected not in text
    assert "# Description" not in text
    assert "One for Bob, one for me." not in text
    assert "Given a year" not in text
    assert "description.md ausente: slug=missing-description" in text


def test_all_skips_missing_canonical_and_reports_exit_0(
    db_engine, tmp_path: Path, caplog
) -> None:
    root = _source_with(tmp_path, "leap", "no-canonical-data")
    with caplog.at_level(logging.INFO):
        exit_code = main(["--all", "--source-dir", str(root)])

    assert exit_code == 0
    records = _result_records(caplog)
    assert len(records) == 2
    assert "slug=leap resultado=imported" in records[0].message
    assert (
        "slug=no-canonical-data resultado=skipped motivo=sem canonical-data.json"
        in records[1].message
    )
    with Session(db_engine) as session:
        assert session.exec(select(func.count(Problem.id))).one() == 1


def test_remote_failure_uses_stdlib_and_reports_exit_1(
    db_engine, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    import urllib.error

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            urllib.error.URLError("offline")
        ),
    )
    with caplog.at_level(logging.INFO):
        exit_code = main(["--all"])

    assert exit_code == 1
    assert len(_result_records(caplog)) == 0
    assert len(_summary_records(caplog)) == 1
    assert "configuração inválida" in caplog.text
    assert re.search(r"exercicios=0 .* falhas=0", caplog.text)
