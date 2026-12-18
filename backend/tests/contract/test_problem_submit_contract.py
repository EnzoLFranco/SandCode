"""Contract tests for `POST /problems/{slug}/submit` (contracts/problem-submit.md)."""

from __future__ import annotations

from sqlmodel import Session, func, select

from models import Problem, Submission, TestCase
from sandbox.runner import ExecutionResult, SandboxUnavailableError


def _create_problem(
    session: Session,
    *,
    slug: str = "soma",
    cases: list[tuple[str, str, bool]] | None = None,
) -> Problem:
    problem = Problem(
        slug=slug,
        title="Soma",
        description="Some dois números",
        difficulty="facil",
    )
    session.add(problem)
    session.commit()
    session.refresh(problem)
    for stdin, expected_output, is_public in cases or [
        ("2 3", "5", True),
        ("-1 1", "0", True),
    ]:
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


def _submission_count(session: Session) -> int:
    return session.exec(select(func.count()).select_from(Submission)).one()


def test_submit_problem_happy_path_returns_metrics_and_persists(
    client, db_session, runner_mock
):
    _create_problem(db_session)
    runner_mock.set_results(
        ExecutionResult(
            stdout="5\n",
            stderr="",
            exit_code=0,
            timed_out=False,
            time_ms=10,
            memory_mb=16.0,
            status="completed",
        ),
        ExecutionResult(
            stdout="0\n",
            stderr="",
            exit_code=0,
            timed_out=False,
            time_ms=8,
            memory_mb=20.5,
            status="completed",
        ),
    )

    response = client.post("/problems/soma/submit", json={"code": "print(5)"})

    assert response.status_code == 200
    body = response.json()
    assert body["time_ms"] == 18
    assert body["memory_mb"] == 20.5
    assert body["status"] == "completed"
    assert body["all_passed"] is True
    assert body["passed_count"] == 2
    assert body["total_count"] == 2
    assert len(body["results"]) == 2

    db_session.expire_all()
    submission = db_session.exec(select(Submission)).one()
    assert submission.time_ms == body["time_ms"]
    assert submission.memory_mb == body["memory_mb"]
    assert submission.status == body["status"]
    assert submission.all_passed is True


def test_submit_problem_timeout_contract(client, db_session, runner_mock):
    _create_problem(
        db_session,
        cases=[("1", "1", True)],
    )
    runner_mock.set_results(
        ExecutionResult(
            stdout="",
            stderr="Tempo limite de 5s excedido.",
            exit_code=137,
            timed_out=True,
            time_ms=5000,
            memory_mb=None,
            status="timeout",
        )
    )

    response = client.post("/problems/soma/submit", json={"code": "while True: pass"})

    assert response.status_code == 200
    body = response.json()
    assert body["time_ms"] == 5000
    assert body["memory_mb"] is None
    assert body["status"] == "timeout"
    assert body["all_passed"] is False
    assert body["passed_count"] == 0
    assert body["total_count"] == 1
    assert body["results"][0]["timed_out"] is True
    assert body["results"][0]["passed"] is False

    db_session.expire_all()
    submission = db_session.exec(select(Submission)).one()
    assert submission.time_ms == 5000
    assert submission.memory_mb is None
    assert submission.status == "timeout"
    assert submission.all_passed is False


def test_submit_problem_invalid_payload_returns_422(
    client, db_session, runner_mock
):
    _create_problem(db_session)

    response = client.post("/problems/soma/submit", json={})

    assert response.status_code == 422
    assert runner_mock.calls == []
    assert _submission_count(db_session) == 0


def test_submit_problem_code_over_limit_returns_422(
    client, db_session, runner_mock
):
    _create_problem(db_session)

    response = client.post(
        "/problems/soma/submit", json={"code": "a" * (64 * 1024 + 1)}
    )

    assert response.status_code == 422
    assert runner_mock.calls == []
    assert _submission_count(db_session) == 0


def test_submit_problem_unknown_slug_returns_404(
    client, db_session, runner_mock
):
    response = client.post(
        "/problems/nao-existe/submit", json={"code": "print(1)"}
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Problema não encontrado"}
    assert runner_mock.calls == []
    assert _submission_count(db_session) == 0


def test_submit_problem_sandbox_unavailable_returns_503_without_host_data(
    client, db_session, runner_mock
):
    _create_problem(db_session)
    runner_mock.set_error(SandboxUnavailableError())

    response = client.post("/problems/soma/submit", json={"code": "print(5)"})

    assert response.status_code == 503
    assert response.json() == {"detail": "Sandbox indisponível"}
    text = response.text.lower()
    for forbidden in ("traceback", "docker", "c:\\\\", "/users/", "hostname"):
        assert forbidden not in text
    assert _submission_count(db_session) == 0
