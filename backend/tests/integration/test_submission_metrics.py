"""Integration tests for metric aggregation and persistence (US1, data-model.md)."""

from __future__ import annotations

from sqlmodel import Session, select

from models import Problem, Submission, TestCase
from sandbox.runner import ExecutionResult


def _create_problem(
    session: Session,
    *,
    slug: str = "soma",
    cases: list[tuple[str, str, bool]],
) -> Problem:
    problem = Problem(
        slug=slug,
        title="Problema de teste",
        description="Descrição",
        difficulty="facil",
    )
    session.add(problem)
    session.commit()
    session.refresh(problem)
    for stdin, expected_output, is_public in cases:
        session.add(
            TestCase(
                problem_id=problem.id,
                stdin=stdin,
                expected_output=expected_output,
                is_public=is_public,
            )
        )
    session.commit()
    return problem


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


def test_aggregation_sums_time_takes_max_memory_and_timeout_precedence(
    client, db_session, runner_mock
):
    _create_problem(
        db_session,
        cases=[
            ("a", "ok-a", True),
            ("b", "ok-b", True),
            ("c", "ok-c", True),
        ],
    )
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
            stderr="Não foi possível obter o resultado da execução no sandbox.",
            exit_code=137,
            time_ms=None,
            memory_mb=None,
            status="error",
        ),
    )

    response = client.post("/problems/soma/submit", json={"code": "print('x')"})

    assert response.status_code == 200
    body = response.json()
    # timeout (5000) + completed (10) + error (None, ignored in sum)
    assert body["time_ms"] == 5010
    # max of non-null peaks
    assert body["memory_mb"] == 16.0
    # timeout has precedence over error and completed
    assert body["status"] == "timeout"
    assert body["all_passed"] is False
    assert body["passed_count"] == 1
    assert body["total_count"] == 3

    db_session.expire_all()
    submission = db_session.exec(select(Submission)).one()
    assert submission.time_ms == body["time_ms"]
    assert submission.memory_mb == body["memory_mb"]
    assert submission.status == body["status"]
    assert submission.passed_count == 1
    assert submission.total_count == 3
    assert submission.all_passed is False


def test_aggregation_error_precedence_and_max_memory_ignores_nulls(
    client, db_session, runner_mock
):
    _create_problem(
        db_session,
        cases=[
            ("a", "ok-a", True),
            ("b", "ok-b", True),
            ("c", "ok-c", True),
        ],
    )
    runner_mock.set_results(
        _run(stdout="ok-a\n", time_ms=12, memory_mb=30.4),
        _run(
            stderr="Não foi possível obter o resultado da execução no sandbox.",
            exit_code=1,
            time_ms=None,
            memory_mb=None,
            status="error",
        ),
        _run(stdout="ok-c\n", time_ms=7, memory_mb=45.2),
    )

    response = client.post("/problems/soma/submit", json={"code": "print('x')"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert body["time_ms"] == 19
    assert body["memory_mb"] == 45.2

    db_session.expire_all()
    submission = db_session.exec(select(Submission)).one()
    assert submission.status == "error"
    assert submission.time_ms == 19
    assert submission.memory_mb == 45.2


def test_aggregation_all_error_has_null_metrics(client, db_session, runner_mock):
    _create_problem(db_session, cases=[("a", "ok-a", True), ("b", "ok-b", True)])
    runner_mock.set_results(
        _run(
            stderr="erro",
            exit_code=1,
            time_ms=None,
            memory_mb=None,
            status="error",
        ),
        _run(
            stderr="erro",
            exit_code=1,
            time_ms=None,
            memory_mb=None,
            status="error",
        ),
    )

    response = client.post("/problems/soma/submit", json={"code": "os._exit(1)"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert body["time_ms"] is None
    assert body["memory_mb"] is None
    assert body["all_passed"] is False

    db_session.expire_all()
    submission = db_session.exec(select(Submission)).one()
    assert submission.status == "error"
    assert submission.time_ms is None
    assert submission.memory_mb is None


def test_exception_metrics_are_non_null(client, db_session, runner_mock):
    _create_problem(db_session, cases=[("a", "ok-a", True)])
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

    response = client.post("/problems/soma/submit", json={"code": "def ("})

    assert response.status_code == 200
    body = response.json()
    assert body["time_ms"] == 8
    assert body["memory_mb"] == 24.7
    assert body["status"] == "completed"
    assert body["all_passed"] is False
    assert body["results"][0]["passed"] is False

    db_session.expire_all()
    submission = db_session.exec(select(Submission)).one()
    assert submission.time_ms == 8
    assert submission.memory_mb == 24.7
    assert submission.status == "completed"
