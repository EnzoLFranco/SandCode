"""Contract tests for `POST /execute` (contracts/execute.md)."""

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
    time_ms: int | None = 12,
    memory_mb: float | None = 45.2,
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


def test_execute_success_returns_metrics_without_persisting(
    client, db_session, runner_mock
):
    runner_mock.set_results(_run(stdout="5\n"))

    response = client.post("/execute", json={"code": "print(5)"})

    assert response.status_code == 200
    body = response.json()
    assert body["stdout"] == "5\n"
    assert body["stderr"] == ""
    assert body["exit_code"] == 0
    assert body["timed_out"] is False
    assert isinstance(body["time_ms"], int)
    assert body["time_ms"] >= 0
    assert isinstance(body["memory_mb"], (int, float))
    assert 0 <= body["memory_mb"] <= 128
    assert _submission_count(db_session) == 0


def test_execute_timeout_contract(client, db_session, runner_mock):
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

    response = client.post("/execute", json={"code": "while True: pass"})

    assert response.status_code == 200
    body = response.json()
    assert body["timed_out"] is True
    assert body["time_ms"] == 5000
    assert body["memory_mb"] is None
    assert body["exit_code"] == 137
    assert _submission_count(db_session) == 0


def test_execute_exception_has_non_null_metrics(client, db_session, runner_mock):
    runner_mock.set_results(
        _run(
            stderr="Traceback (most recent call last):\nSyntaxError: invalid syntax",
            exit_code=1,
            timed_out=False,
            time_ms=8,
            memory_mb=24.7,
            status="completed",
        )
    )

    response = client.post("/execute", json={"code": "def ("})

    assert response.status_code == 200
    body = response.json()
    assert body["exit_code"] == 1
    assert body["timed_out"] is False
    assert body["time_ms"] == 8
    assert body["memory_mb"] == 24.7
    assert _submission_count(db_session) == 0


def test_execute_invalid_payload_returns_422(
    client, db_session, runner_mock
):
    response = client.post("/execute", json={})

    assert response.status_code == 422
    assert runner_mock.calls == []
    assert _submission_count(db_session) == 0


def test_execute_code_over_limit_returns_422(
    client, db_session, runner_mock
):
    response = client.post(
        "/execute", json={"code": "a" * (64 * 1024 + 1)}
    )

    assert response.status_code == 422
    assert runner_mock.calls == []
    assert _submission_count(db_session) == 0


def test_execute_ignores_client_supplied_metrics(
    client, db_session, runner_mock
):
    runner_mock.set_results(_run(stdout="ok\n", time_ms=12, memory_mb=45.2))

    response = client.post(
        "/execute",
        json={
            "code": "print('ok')",
            "stdin": "",
            "time_ms": 9999,
            "memory_mb": 999,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["time_ms"] == 12
    assert body["memory_mb"] == 45.2
    assert _submission_count(db_session) == 0


def test_execute_sandbox_unavailable_returns_503_without_host_data(
    client, db_session, runner_mock
):
    runner_mock.set_error(SandboxUnavailableError())

    response = client.post("/execute", json={"code": "print(1)"})

    assert response.status_code == 503
    assert response.json() == {"detail": "Sandbox indisponível"}
    text = response.text.lower()
    for forbidden in ("traceback", "docker", "users", "hostname", "c:\\"):
        assert forbidden not in text
    assert _submission_count(db_session) == 0
