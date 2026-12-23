"""Testes de contrato/regressão da API após importação (Princípio II, T042)."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from sandbox.runner import ExecutionResult, SandboxUnavailableError

from importer.cli import main

SOURCE_DIR = Path(__file__).parent / "fixtures" / "exercism"

PUBLIC_STDINS = {'{"a":1,"b":2}': "1", '{"a":2,"b":3}': "2", '{"a":3}': "3"}
HIDDEN_STDINS = {'{"a":4}': "4", '{"a":5}': "5"}
HIDDEN_SENTINELS = (
    *HIDDEN_STDINS,
    "SECRET-HIDDEN-STDERR",
    "SECRET-HIDDEN-STDOUT",
    "sem descrição no grupo",
    "caso raiz",
)
INTERNAL_FIELDS = ("source", "source_uuid", "context_description")


def _assert_no_hidden_data(text: str) -> None:
    for sentinel in HIDDEN_SENTINELS:
        assert sentinel not in text


def _runner(mode: str):
    def run(code: str, stdin: str) -> ExecutionResult:
        if stdin in PUBLIC_STDINS:
            return ExecutionResult(
                stdout=f"{PUBLIC_STDINS[stdin]}\n",
                stderr="",
                exit_code=0,
                timed_out=False,
                time_ms=10,
                memory_mb=16.0,
                status="completed",
            )
        secret = "SECRET-HIDDEN-STDERR"
        if mode == "success":
            return ExecutionResult(
                stdout=f"{HIDDEN_STDINS[stdin]}\n",
                stderr=secret,
                exit_code=0,
                timed_out=False,
                time_ms=10,
                memory_mb=16.0,
                status="completed",
            )
        if mode == "exception":
            return ExecutionResult(
                stdout="SECRET-HIDDEN-STDOUT",
                stderr=f"Traceback: {stdin} {secret}",
                exit_code=1,
                timed_out=False,
                time_ms=8,
                memory_mb=24.7,
                status="completed",
            )
        if mode == "timeout":
            return ExecutionResult(
                stdout="SECRET-HIDDEN-STDOUT",
                stderr=f"{secret} Tempo limite de 5s excedido.",
                exit_code=137,
                timed_out=True,
                time_ms=5000,
                memory_mb=None,
                status="timeout",
            )
        raise AssertionError(mode)

    return run


def test_get_endpoints_preserve_public_shapes_and_hide_internals(
    db_engine, client
) -> None:
    assert main(["--exercise", "nested-cases", "--source-dir", str(SOURCE_DIR)]) == 0

    list_response = client.get("/problems")
    assert list_response.status_code == 200
    _assert_no_hidden_data(list_response.text)
    summary = next(item for item in list_response.json() if item["slug"] == "nested-cases")
    assert set(summary) == {"id", "slug", "title", "difficulty"}
    assert not any(field in list_response.text for field in INTERNAL_FIELDS)

    detail_response = client.get("/problems/nested-cases")
    assert detail_response.status_code == 200
    _assert_no_hidden_data(detail_response.text)
    detail = detail_response.json()
    assert set(detail) == {
        "id",
        "slug",
        "title",
        "description",
        "difficulty",
        "examples",
    }
    assert not any(field in detail_response.text for field in INTERNAL_FIELDS)
    assert [example["stdin"] for example in detail["examples"]] == list(PUBLIC_STDINS)
    assert [
        example["expected_output"] for example in detail["examples"]
    ] == list(PUBLIC_STDINS.values())


@pytest.mark.parametrize("mode", ["success", "exception", "timeout", "infra"])
def test_submit_response_and_logs_never_expose_hidden_cases(
    db_engine, client, runner_mock, caplog, mode: str
) -> None:
    assert main(["--exercise", "nested-cases", "--source-dir", str(SOURCE_DIR)]) == 0
    if mode == "infra":
        runner_mock.set_error(SandboxUnavailableError())
    else:
        runner_mock.default = _runner(mode)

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
    assert set(body) == {
        "all_passed",
        "passed_count",
        "total_count",
        "status",
        "time_ms",
        "memory_mb",
        "results",
    }
    assert set(body["results"][0]) == {
        "stdin",
        "expected_output",
        "actual_output",
        "passed",
        "stderr",
        "timed_out",
    }
    assert [result["stdin"] for result in body["results"]] == list(PUBLIC_STDINS)
    assert body["total_count"] == 3
    assert body["passed_count"] == 3
    assert body["all_passed"] is (mode == "success")


def test_invalid_payload_and_unknown_slug_do_not_expose_hidden_cases(
    db_engine, client, runner_mock, caplog
) -> None:
    assert main(["--exercise", "nested-cases", "--source-dir", str(SOURCE_DIR)]) == 0

    with caplog.at_level(logging.DEBUG):
        invalid = client.post("/problems/nested-cases/submit", json={})
        missing = client.post("/problems/slug-inexistente/submit", json={"code": "x"})

    assert invalid.status_code == 422
    assert missing.status_code == 404
    assert runner_mock.calls == []
    _assert_no_hidden_data(invalid.text + missing.text + caplog.text)
