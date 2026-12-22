"""Testes de integração/contrato de isolamento de casos ocultos (T022)."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from sqlmodel import Session, func, select

from importer.cli import main
from models import Problem, TestCase
from sandbox.runner import ExecutionResult, SandboxUnavailableError

FIXTURES = Path(__file__).parent / "fixtures" / "exercism" / "exercises"
SOURCE_DIR = FIXTURES.parent

PUBLIC_MAP = {'{"a":1,"b":2}': "1", '{"a":2,"b":3}': "2", '{"a":3}': "3"}
HIDDEN_MAP = {'{"a":4}': "4", '{"a":5}': "5"}
HIDDEN_CONTEXTS = ("sem descrição no grupo", "caso raiz")
HIDDEN_SENTINELS = (
    *HIDDEN_MAP.keys(),
    "SECRET-HIDDEN-STDERR",
    "SECRET-HIDDEN-STDOUT",
    *HIDDEN_CONTEXTS,
)
PUBLIC_STDINS = list(PUBLIC_MAP)
PUBLIC_EXPECTEDS = list(PUBLIC_MAP.values())


def _import(slug: str, caplog=None, level: int = logging.INFO) -> int:
    argv = ["--exercise", slug, "--source-dir", str(SOURCE_DIR)]
    if caplog is None:
        return main(argv)
    with caplog.at_level(level):
        return main(argv)


def _assert_no_hidden_data(text: str) -> None:
    for sentinel in HIDDEN_SENTINELS:
        assert sentinel not in text


def _runner_behavior(mode: str):
    def run(code: str, stdin: str) -> ExecutionResult:
        if stdin in PUBLIC_MAP:
            return ExecutionResult(
                stdout=f"{PUBLIC_MAP[stdin]}\n",
                stderr="",
                exit_code=0,
                timed_out=False,
                time_ms=10,
                memory_mb=16.0,
                status="completed",
            )
        secret = "SECRET-HIDDEN-STDERR" if stdin in HIDDEN_MAP else "SECRET-HIDDEN-STDOUT"
        if mode == "success":
            return ExecutionResult(
                stdout=f"{HIDDEN_MAP[stdin]}\n",
                stderr=secret,
                exit_code=0,
                timed_out=False,
                time_ms=10,
                memory_mb=16.0,
                status="completed",
            )
        if mode == "exception":
            return ExecutionResult(
                stdout=secret,
                stderr=f"Traceback: {stdin} {secret}",
                exit_code=1,
                timed_out=False,
                time_ms=8,
                memory_mb=24.7,
                status="completed",
            )
        if mode == "timeout":
            return ExecutionResult(
                stdout=secret,
                stderr=f"{secret} Tempo limite de 5s excedido.",
                exit_code=137,
                timed_out=True,
                time_ms=5000,
                memory_mb=None,
                status="timeout",
            )
        raise AssertionError(f"modo desconhecido: {mode}")

    return run


def test_nested_cases_visibility_flags_and_counts(db_engine) -> None:
    assert _import("nested-cases") == 0

    with Session(db_engine) as session:
        problem = session.exec(
            select(Problem).where(Problem.slug == "nested-cases")
        ).one()
        cases = session.exec(
            select(TestCase).where(TestCase.problem_id == problem.id)
        ).all()

    by_uuid = {case.source_uuid: case for case in cases}
    assert len(cases) == 5
    assert {uuid for uuid, case in by_uuid.items() if case.is_public} == {
        "nc-1",
        "nc-2",
        "nc-3",
    }
    assert {uuid for uuid, case in by_uuid.items() if not case.is_public} == {
        "nc-4",
        "nc-5",
    }
    assert problem.source == "exercism"
    assert all(case.context_description and case.source_uuid for case in cases)


def test_get_problem_returns_only_public_examples_without_internal_fields(
    db_engine, client
) -> None:
    assert _import("nested-cases") == 0

    response = client.get("/problems/nested-cases")

    assert response.status_code == 200
    _assert_no_hidden_data(response.text)
    body = response.json()
    assert set(body) == {
        "id",
        "slug",
        "title",
        "description",
        "difficulty",
        "examples",
    }
    assert [example["stdin"] for example in body["examples"]] == PUBLIC_STDINS
    assert [
        example["expected_output"] for example in body["examples"]
    ] == PUBLIC_EXPECTEDS


@pytest.mark.parametrize("mode", ["success", "exception", "timeout", "infra"])
def test_submit_never_exposes_hidden_cases(
    db_engine, client, runner_mock, caplog, mode: str
) -> None:
    assert _import("nested-cases") == 0
    if mode == "infra":
        runner_mock.set_error(SandboxUnavailableError())
    else:
        runner_mock.default = _runner_behavior(mode)

    with caplog.at_level(logging.DEBUG):
        response = client.post(
            "/problems/nested-cases/submit", json={"code": "print(1)"}
        )

    _assert_no_hidden_data(response.text)
    _assert_no_hidden_data(caplog.text)

    if mode == "infra":
        assert response.status_code == 503
        assert response.json() == {"detail": "Sandbox indisponível"}
        return

    assert response.status_code == 200
    body = response.json()
    assert [result["stdin"] for result in body["results"]] == PUBLIC_STDINS
    assert [
        result["expected_output"] for result in body["results"]
    ] == PUBLIC_EXPECTEDS
    assert body["total_count"] == 3
    assert body["passed_count"] == 3
    if mode == "success":
        assert body["all_passed"] is True
        assert body["status"] == "completed"
    elif mode == "exception":
        assert body["all_passed"] is False
        assert body["status"] == "completed"
    elif mode == "timeout":
        assert body["all_passed"] is False
        assert body["status"] == "timeout"
        assert all(not result["timed_out"] for result in body["results"])


@pytest.mark.parametrize("slug", ["singleton-case", "all-error"])
def test_low_importable_case_count_is_skipped_without_writes(
    db_engine, caplog, slug: str
) -> None:
    with caplog.at_level(logging.INFO):
        exit_code = _import(slug)

    assert exit_code == 0
    assert (
        f"slug={slug} resultado=skipped motivo=menos de 2 casos importáveis"
        in caplog.text
    )
    with Session(db_engine) as session:
        assert session.exec(select(func.count(Problem.id))).one() == 0
        assert session.exec(select(func.count(TestCase.id))).one() == 0


def test_reimport_refreshes_is_public(db_engine) -> None:
    assert _import("nested-cases") == 0
    with Session(db_engine) as session:
        problem = session.exec(
            select(Problem).where(Problem.slug == "nested-cases")
        ).one()
        for case in session.exec(
            select(TestCase).where(TestCase.problem_id == problem.id)
        ).all():
            case.is_public = not case.is_public
        session.commit()

    assert _import("nested-cases") == 0
    with Session(db_engine) as session:
        problem = session.exec(
            select(Problem).where(Problem.slug == "nested-cases")
        ).one()
        cases = session.exec(
            select(TestCase).where(TestCase.problem_id == problem.id)
        ).all()
    assert {case.source_uuid for case in cases if case.is_public} == {
        "nc-1",
        "nc-2",
        "nc-3",
    }
