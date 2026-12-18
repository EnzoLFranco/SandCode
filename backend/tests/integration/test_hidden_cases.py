"""Integration/security tests for hidden test case isolation (Principle II)."""

from __future__ import annotations

import logging

import pytest
from sqlmodel import Session, func, select

from models import Problem, Submission, TestCase
from sandbox.runner import ExecutionResult, SandboxUnavailableError

HIDDEN_STDIN_1 = "hidden-secret-stdin-ace"
HIDDEN_EXPECTED_1 = "hidden-secret-expected-bdf"
HIDDEN_STDIN_2 = "hidden-secret-stdin-999"
HIDDEN_EXPECTED_2 = "hidden-secret-expected-888"
HIDDEN_SECRETS = (
    HIDDEN_STDIN_1,
    HIDDEN_EXPECTED_1,
    HIDDEN_STDIN_2,
    HIDDEN_EXPECTED_2,
    "SECRET-STDERR-LEAK",
)


def _create_problem(
    session: Session,
    *,
    slug: str,
    public_cases: list[tuple[str, str]],
    hidden_cases: list[tuple[str, str]],
) -> Problem:
    problem = Problem(
        slug=slug,
        title="Problema com ocultos",
        description="Descrição",
        difficulty="medio",
    )
    session.add(problem)
    session.commit()
    session.refresh(problem)
    for stdin, expected_output in public_cases:
        session.add(
            TestCase(
                problem_id=problem.id,
                stdin=stdin,
                expected_output=expected_output,
                is_public=True,
            )
        )
    for stdin, expected_output in hidden_cases:
        session.add(
            TestCase(
                problem_id=problem.id,
                stdin=stdin,
                expected_output=expected_output,
                is_public=False,
            )
        )
    session.commit()
    return problem


def _json_shape(value):
    if isinstance(value, dict):
        return {key: _json_shape(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [_json_shape(item) for item in value]
    if value is None:
        return None
    return type(value).__name__


def _assert_no_secrets(text: str) -> None:
    for secret in HIDDEN_SECRETS:
        assert secret not in text


PUBLIC_CASES = [("pub-1", "out-1"), ("pub-2", "out-2")]
HIDDEN_CASES = [
    (HIDDEN_STDIN_1, HIDDEN_EXPECTED_1),
    (HIDDEN_STDIN_2, HIDDEN_EXPECTED_2),
]


def _public_runner(hidden_behavior):
    """Runner that passes public cases and delegates hidden cases to behavior."""

    def run(code: str, stdin: str) -> ExecutionResult:
        public_map = {"pub-1": "out-1", "pub-2": "out-2"}
        if stdin in public_map:
            return ExecutionResult(
                stdout=f"{public_map[stdin]}\n",
                stderr="",
                exit_code=0,
                timed_out=False,
                time_ms=10,
                memory_mb=16.0,
                status="completed",
            )
        return hidden_behavior(stdin)

    return run


def test_hidden_success_data_never_exposed_and_shape_matches_public_only(
    client, db_session, runner_mock
):
    _create_problem(
        db_session,
        slug="com-ocultos",
        public_cases=PUBLIC_CASES,
        hidden_cases=HIDDEN_CASES,
    )
    _create_problem(
        db_session,
        slug="so-publicos",
        public_cases=PUBLIC_CASES,
        hidden_cases=[],
    )

    def hidden_success(stdin: str) -> ExecutionResult:
        expected = {
            HIDDEN_STDIN_1: HIDDEN_EXPECTED_1,
            HIDDEN_STDIN_2: HIDDEN_EXPECTED_2,
        }[stdin]
        # Deliberately echo secret case data in hidden fields to prove filtering.
        return ExecutionResult(
            stdout=f"{expected}\n",
            stderr=f"{stdin} SECRET-STDERR-LEAK",
            exit_code=0,
            timed_out=False,
            time_ms=10,
            memory_mb=32.0,
            status="completed",
        )

    runner_mock.set_results()
    runner_mock.default = _public_runner(hidden_success)

    hidden_response = client.post("/problems/com-ocultos/submit", json={"code": "ok"})
    public_response = client.post("/problems/so-publicos/submit", json={"code": "ok"})

    assert hidden_response.status_code == 200
    assert public_response.status_code == 200
    _assert_no_secrets(hidden_response.text)

    hidden_body = hidden_response.json()
    public_body = public_response.json()

    # results/passed_count/total_count contain only public cases.
    assert [r["stdin"] for r in hidden_body["results"]] == ["pub-1", "pub-2"]
    assert [r["expected_output"] for r in hidden_body["results"]] == [
        "out-1",
        "out-2",
    ]
    assert hidden_body["passed_count"] == 2
    assert hidden_body["total_count"] == 2
    assert hidden_body["all_passed"] is True

    # Metric keys and types are indistinguishable from a public-only problem.
    assert set(hidden_body.keys()) == set(public_body.keys())
    for metric in ("time_ms", "memory_mb", "status"):
        assert metric in hidden_body
        assert _json_shape(hidden_body[metric]) == _json_shape(public_body[metric])
    assert _json_shape(hidden_body) == _json_shape(public_body)


def test_hidden_outcome_does_not_change_public_counts(
    client, db_session, runner_mock
):
    _create_problem(
        db_session,
        slug="com-ocultos",
        public_cases=PUBLIC_CASES,
        hidden_cases=HIDDEN_CASES,
    )

    def hidden_failure(stdin: str) -> ExecutionResult:
        return ExecutionResult(
            stdout=f"{stdin} {HIDDEN_EXPECTED_1}\n",
            stderr="SECRET-STDERR-LEAK",
            exit_code=1,
            timed_out=False,
            time_ms=8,
            memory_mb=24.7,
            status="completed",
        )

    runner_mock.default = _public_runner(hidden_failure)

    response = client.post("/problems/com-ocultos/submit", json={"code": "ok"})

    assert response.status_code == 200
    _assert_no_secrets(response.text)
    body = response.json()
    assert body["passed_count"] == 2
    assert body["total_count"] == 2
    assert body["all_passed"] is False
    assert [r["passed"] for r in body["results"]] == [True, True]
    # Metrics still aggregate public + hidden executions.
    assert body["time_ms"] == 36
    assert body["memory_mb"] == 24.7
    assert body["status"] == "completed"


def test_hidden_exception_data_never_exposed(client, db_session, runner_mock):
    _create_problem(
        db_session,
        slug="com-ocultos",
        public_cases=PUBLIC_CASES,
        hidden_cases=HIDDEN_CASES,
    )

    def hidden_exception(stdin: str) -> ExecutionResult:
        return ExecutionResult(
            stdout=HIDDEN_EXPECTED_2,
            stderr=f"Traceback: {stdin} {HIDDEN_EXPECTED_2} SECRET-STDERR-LEAK",
            exit_code=1,
            timed_out=False,
            time_ms=8,
            memory_mb=24.7,
            status="completed",
        )

    runner_mock.default = _public_runner(hidden_exception)

    response = client.post("/problems/com-ocultos/submit", json={"code": "boom"})

    assert response.status_code == 200
    _assert_no_secrets(response.text)
    body = response.json()
    assert body["status"] == "completed"
    assert body["all_passed"] is False
    assert [r["stdin"] for r in body["results"]] == ["pub-1", "pub-2"]
    assert all(r["passed"] for r in body["results"])


def test_hidden_timeout_data_never_exposed(client, db_session, runner_mock):
    _create_problem(
        db_session,
        slug="com-ocultos",
        public_cases=PUBLIC_CASES,
        hidden_cases=HIDDEN_CASES,
    )

    def hidden_timeout(stdin: str) -> ExecutionResult:
        return ExecutionResult(
            stdout=f"{stdin} {HIDDEN_EXPECTED_1}",
            stderr="Tempo limite de 5s excedido.",
            exit_code=137,
            timed_out=True,
            time_ms=5000,
            memory_mb=None,
            status="timeout",
        )

    runner_mock.default = _public_runner(hidden_timeout)

    response = client.post("/problems/com-ocultos/submit", json={"code": "loop"})

    assert response.status_code == 200
    _assert_no_secrets(response.text)
    body = response.json()
    assert body["status"] == "timeout"
    assert body["time_ms"] == 10020
    assert body["memory_mb"] == 16.0
    assert body["all_passed"] is False
    assert [r["timed_out"] for r in body["results"]] == [False, False]
    assert body["passed_count"] == 2
    assert body["total_count"] == 2


def test_hidden_data_never_exposed_on_invalid_payload(
    client, db_session, runner_mock
):
    _create_problem(
        db_session,
        slug="com-ocultos",
        public_cases=PUBLIC_CASES,
        hidden_cases=HIDDEN_CASES,
    )

    response = client.post("/problems/com-ocultos/submit", json={})

    assert response.status_code == 422
    _assert_no_secrets(response.text)
    assert runner_mock.calls == []
    assert db_session.exec(select(func.count()).select_from(Submission)).one() == 0


def test_hidden_data_never_exposed_on_infrastructure_error(
    client, db_session, runner_mock
):
    _create_problem(
        db_session,
        slug="com-ocultos",
        public_cases=PUBLIC_CASES,
        hidden_cases=HIDDEN_CASES,
    )
    runner_mock.set_error(SandboxUnavailableError())

    response = client.post("/problems/com-ocultos/submit", json={"code": "ok"})

    assert response.status_code == 503
    assert response.json() == {"detail": "Sandbox indisponível"}
    _assert_no_secrets(response.text)
    assert db_session.exec(select(func.count()).select_from(Submission)).one() == 0


def test_hidden_data_never_logged(client, db_session, runner_mock, caplog, capsys):
    _create_problem(
        db_session,
        slug="com-ocultos",
        public_cases=PUBLIC_CASES,
        hidden_cases=HIDDEN_CASES,
    )

    def hidden_mixed(stdin: str) -> ExecutionResult:
        if stdin == HIDDEN_STDIN_1:
            return ExecutionResult(
                stdout=HIDDEN_EXPECTED_1,
                stderr=f"{stdin} SECRET-STDERR-LEAK",
                exit_code=1,
                timed_out=False,
                time_ms=8,
                memory_mb=24.7,
                status="completed",
            )
        return ExecutionResult(
            stdout=HIDDEN_EXPECTED_2,
            stderr="Tempo limite de 5s excedido.",
            exit_code=137,
            timed_out=True,
            time_ms=5000,
            memory_mb=None,
            status="timeout",
        )

    runner_mock.default = _public_runner(hidden_mixed)

    with caplog.at_level(logging.DEBUG):
        response = client.post("/problems/com-ocultos/submit", json={"code": "ok"})

    assert response.status_code == 200
    assert HIDDEN_STDIN_1 not in caplog.text
    for secret in HIDDEN_SECRETS:
        assert secret not in caplog.text
    captured = capsys.readouterr()
    assert HIDDEN_STDIN_1 not in captured.out
    assert HIDDEN_STDIN_1 not in captured.err
    for secret in HIDDEN_SECRETS:
        assert secret not in captured.out
        assert secret not in captured.err
