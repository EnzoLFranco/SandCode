"""Contract tests for `POST /submit` (contracts/submit.md)."""

from __future__ import annotations

from sqlmodel import Session, func, select

from models import Submission
from sandbox.runner import ExecutionResult, SandboxUnavailableError


def _submission_count(session: Session) -> int:
    return session.exec(select(func.count()).select_from(Submission)).one()


def _run(
    *,
    stdout: str = "",
    stderr: str = "",
    exit_code: int = 0,
    timed_out: bool = False,
    time_ms: int | None = 10,
    memory_mb: float | None = 16.0,
    status: str = "completed",
) -> ExecutionResult:
    return ExecutionResult(
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        timed_out=timed_out,
        time_ms=time_ms,
        memory_mb=memory_mb,
        status=status,
    )


def test_submit_success_returns_all_payload_results_and_metrics(
    client, db_session, runner_mock
):
    runner_mock.set_results(
        _run(stdout="5\n", time_ms=10, memory_mb=16.0),
        _run(stdout="0\n", time_ms=8, memory_mb=20.5),
    )

    response = client.post(
        "/submit",
        json={
            "code": "print(5)",
            "test_cases": [
                {"stdin": "2 3", "expected_output": "5"},
                {"stdin": "-1 1", "expected_output": "0"},
            ],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["time_ms"] == 18
    assert body["memory_mb"] == 20.5
    assert body["status"] == "completed"
    assert body["all_passed"] is True
    assert body["passed_count"] == 2
    assert body["total_count"] == 2
    assert [r["stdin"] for r in body["results"]] == ["2 3", "-1 1"]
    assert _submission_count(db_session) == 0


def test_submit_timeout_contract(client, db_session, runner_mock):
    runner_mock.set_results(
        _run(
            stderr="Tempo limite de 5s excedido.",
            exit_code=137,
            timed_out=True,
            time_ms=5000,
            memory_mb=None,
            status="timeout",
        )
    )

    response = client.post(
        "/submit",
        json={
            "code": "while True: pass",
            "test_cases": [{"stdin": "1", "expected_output": "1"}],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["time_ms"] == 5000
    assert body["memory_mb"] is None
    assert body["status"] == "timeout"
    assert body["all_passed"] is False
    assert body["passed_count"] == 0
    assert body["total_count"] == 1
    assert body["results"][0]["timed_out"] is True
    assert _submission_count(db_session) == 0


def test_submit_aggregation_sums_time_and_uses_max_memory(
    client, db_session, runner_mock
):
    runner_mock.set_results(
        _run(stdout="ok-a\n", time_ms=10, memory_mb=16.0),
        _run(
            stderr="Tempo limite de 5s excedido.",
            exit_code=137,
            timed_out=True,
            time_ms=5000,
            memory_mb=None,
            status="timeout",
        ),
        _run(
            stderr="erro",
            exit_code=1,
            time_ms=None,
            memory_mb=None,
            status="error",
        ),
    )

    response = client.post(
        "/submit",
        json={
            "code": "print('x')",
            "test_cases": [
                {"stdin": "a", "expected_output": "ok-a"},
                {"stdin": "b", "expected_output": "ok-b"},
                {"stdin": "c", "expected_output": "ok-c"},
            ],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["time_ms"] == 5010
    assert body["memory_mb"] == 16.0
    assert body["status"] == "timeout"
    assert body["all_passed"] is False
    assert body["passed_count"] == 1
    assert body["total_count"] == 3
    assert len(body["results"]) == 3
    assert _submission_count(db_session) == 0


def test_submit_error_status_precedes_completed(client, db_session, runner_mock):
    runner_mock.set_results(
        _run(stdout="ok\n", time_ms=12, memory_mb=30.4),
        _run(
            stderr="erro",
            exit_code=1,
            time_ms=None,
            memory_mb=None,
            status="error",
        ),
    )

    response = client.post(
        "/submit",
        json={
            "code": "print('x')",
            "test_cases": [
                {"stdin": "a", "expected_output": "ok"},
                {"stdin": "b", "expected_output": "ok"},
            ],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert body["time_ms"] == 12
    assert body["memory_mb"] == 30.4
    assert _submission_count(db_session) == 0


def test_submit_all_errors_have_null_metrics(client, db_session, runner_mock):
    runner_mock.set_results(
        _run(
            stderr="erro",
            exit_code=1,
            time_ms=None,
            memory_mb=None,
            status="error",
        )
    )

    response = client.post(
        "/submit",
        json={
            "code": "os._exit(1)",
            "test_cases": [{"stdin": "", "expected_output": "ok"}],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert body["time_ms"] is None
    assert body["memory_mb"] is None
    assert _submission_count(db_session) == 0


def test_submit_invalid_payload_returns_422(client, db_session, runner_mock):
    response = client.post("/submit", json={})

    assert response.status_code == 422
    assert runner_mock.calls == []
    assert _submission_count(db_session) == 0


def test_submit_code_over_limit_returns_422(client, db_session, runner_mock):
    response = client.post(
        "/submit",
        json={
            "code": "a" * (64 * 1024 + 1),
            "test_cases": [{"stdin": "", "expected_output": "ok"}],
        },
    )

    assert response.status_code == 422
    assert runner_mock.calls == []
    assert _submission_count(db_session) == 0


def test_submit_ignores_client_supplied_metrics(
    client, db_session, runner_mock
):
    runner_mock.set_results(_run(stdout="ok\n", time_ms=12, memory_mb=45.2))

    response = client.post(
        "/submit",
        json={
            "code": "print('ok')",
            "test_cases": [
                {
                    "stdin": "",
                    "expected_output": "ok",
                    "time_ms": 1,
                    "memory_mb": 2,
                }
            ],
            "time_ms": 9999,
            "memory_mb": 999,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["time_ms"] == 12
    assert body["memory_mb"] == 45.2
    assert _submission_count(db_session) == 0


def test_submit_sandbox_unavailable_returns_503_without_host_data(
    client, db_session, runner_mock
):
    runner_mock.set_error(SandboxUnavailableError())

    response = client.post(
        "/submit",
        json={
            "code": "print(1)",
            "test_cases": [{"stdin": "", "expected_output": "1"}],
        },
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Sandbox indisponível"}
    text = response.text.lower()
    for forbidden in ("traceback", "docker", "users", "hostname", "c:\\"):
        assert forbidden not in text
    assert _submission_count(db_session) == 0
