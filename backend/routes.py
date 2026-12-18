"""Rotas da API da plataforma de exercícios."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from database import get_session
from models import Problem, Submission
from sandbox import runner
from schemas import (
    ExecuteRequest,
    ExecuteResponse,
    ProblemDetail,
    ProblemExample,
    ProblemSubmitRequest,
    ProblemSummary,
    SubmissionStatus,
    SubmitRequest,
    SubmitResponse,
    TestCaseResult,
)

router = APIRouter()
logger = logging.getLogger(__name__)


def _aggregate_metrics(
    executions: list[runner.ExecutionResult],
) -> tuple[int | None, float | None, SubmissionStatus]:
    """Agrega métricas de todas as execuções (data-model.md).

    `time_ms` é a soma dos tempos não nulos (timeout já contribui com 5000);
    `memory_mb` é o maior pico não nulo; o status segue a precedência
    timeout > error > completed.
    """
    time_values = [run.time_ms for run in executions if run.time_ms is not None]
    total_time = sum(time_values) if time_values else None

    memory_values = [
        run.memory_mb for run in executions if run.memory_mb is not None
    ]
    peak_memory = None
    if memory_values:
        peak_memory = round(min(128.0, max(0.0, max(memory_values))), 1)

    if any(run.status == "timeout" for run in executions):
        status: SubmissionStatus = "timeout"
    elif any(run.status == "error" for run in executions):
        status = "error"
    else:
        status = "completed"

    return total_time, peak_memory, status


@router.get("/health")
def health() -> dict:
    """
    Confirma que a API está de pé e que o ambiente de execução (Docker +
    imagem sandbox) está pronto pra rodar código.
    """
    return runner.check_sandbox_health()


@router.post("/execute", response_model=ExecuteResponse)
def execute_code(req: ExecuteRequest) -> ExecuteResponse:
    """Roda um código livre e devolve stdout/stderr/exit code, sem validar nada."""
    result = runner.run_python(req.code, req.stdin)
    logger.info(
        "execute concluído: status=%s timed_out=%s time_ms=%s memory_mb=%s",
        result.status,
        result.timed_out,
        result.time_ms,
        result.memory_mb,
    )
    return ExecuteResponse(
        stdout=result.stdout,
        stderr=result.stderr,
        exit_code=result.exit_code,
        timed_out=result.timed_out,
        time_ms=result.time_ms,
        memory_mb=result.memory_mb,
    )


@router.post("/submit", response_model=SubmitResponse)
def submit_code(req: SubmitRequest) -> SubmitResponse:
    """
    Roda o código contra cada caso de teste e compara o output real com
    o esperado. A comparação ignora espaços/quebras de linha nas pontas
    (.strip()), que é o padrão usado por plataformas como o LeetCode.
    """
    results: list[TestCaseResult] = []
    executions: list[runner.ExecutionResult] = []

    for case in req.test_cases:
        run = runner.run_python(req.code, case.stdin)
        executions.append(run)
        actual = run.stdout.strip()
        expected = case.expected_output.strip()
        passed = (
            run.status == "completed"
            and not run.timed_out
            and run.exit_code == 0
            and actual == expected
        )

        results.append(
            TestCaseResult(
                stdin=case.stdin,
                expected_output=case.expected_output,
                actual_output=run.stdout,
                passed=passed,
                stderr=run.stderr,
                timed_out=run.timed_out,
            )
        )

    time_ms, memory_mb, status = _aggregate_metrics(executions)
    passed_count = sum(1 for r in results if r.passed)
    logger.info(
        "submit concluído: casos=%d status=%s time_ms=%s memory_mb=%s "
        "passed_count=%d",
        len(results),
        status,
        time_ms,
        memory_mb,
        passed_count,
    )
    return SubmitResponse(
        all_passed=passed_count == len(results),
        passed_count=passed_count,
        total_count=len(results),
        status=status,
        time_ms=time_ms,
        memory_mb=memory_mb,
        results=results,
    )


@router.get("/problems", response_model=list[ProblemSummary])
def list_problems(session: Session = Depends(get_session)) -> list[Problem]:
    """Lista todos os problemas cadastrados (sem enunciado completo)."""
    return session.exec(select(Problem)).all()


@router.get("/problems/{slug}", response_model=ProblemDetail)
def get_problem(slug: str, session: Session = Depends(get_session)) -> dict:
    """Devolve o enunciado de um problema e seus casos de teste públicos."""
    problem = session.exec(select(Problem).where(Problem.slug == slug)).first()
    if not problem:
        raise HTTPException(status_code=404, detail="Problema não encontrado")

    examples = [
        ProblemExample(stdin=tc.stdin, expected_output=tc.expected_output)
        for tc in problem.test_cases
        if tc.is_public
    ]
    return {
        "id": problem.id,
        "slug": problem.slug,
        "title": problem.title,
        "description": problem.description,
        "difficulty": problem.difficulty,
        "examples": examples,
    }


@router.post("/problems/{slug}/submit", response_model=SubmitResponse)
def submit_problem(
    slug: str, req: ProblemSubmitRequest, session: Session = Depends(get_session)
) -> SubmitResponse:
    """
    Roda o código contra TODOS os casos de teste do problema (públicos e
    ocultos), agrega as métricas, salva o resultado no histórico de
    submissões e retorna apenas os casos públicos (Princípio II).
    """
    problem = session.exec(select(Problem).where(Problem.slug == slug)).first()
    if not problem:
        raise HTTPException(status_code=404, detail="Problema não encontrado")

    all_results: list[TestCaseResult] = []
    public_results: list[TestCaseResult] = []
    executions: list[runner.ExecutionResult] = []

    for case in problem.test_cases:
        run = runner.run_python(req.code, case.stdin)
        executions.append(run)
        actual = run.stdout.strip()
        expected = case.expected_output.strip()
        passed = (
            run.status == "completed"
            and not run.timed_out
            and run.exit_code == 0
            and actual == expected
        )

        case_result = TestCaseResult(
            stdin=case.stdin,
            expected_output=case.expected_output,
            actual_output=run.stdout,
            passed=passed,
            stderr=run.stderr,
            timed_out=run.timed_out,
        )
        all_results.append(case_result)
        if case.is_public:
            public_results.append(case_result)

    time_ms, memory_mb, status = _aggregate_metrics(executions)

    # A persistência reflete a avaliação completa (públicos + ocultos).
    full_passed_count = sum(1 for result in all_results if result.passed)
    full_total_count = len(all_results)
    all_passed = full_passed_count == full_total_count

    # A resposta expõe apenas os casos públicos; ocultos não são contados.
    public_passed_count = sum(1 for result in public_results if result.passed)

    submission = Submission(
        problem_id=problem.id,
        code=req.code,
        passed_count=full_passed_count,
        total_count=full_total_count,
        all_passed=all_passed,
        time_ms=time_ms,
        memory_mb=memory_mb,
        status=status,
    )
    session.add(submission)
    session.commit()
    logger.info(
        "submissão de problema concluída: slug=%s status=%s time_ms=%s "
        "memory_mb=%s public_passed=%d public_total=%d",
        slug,
        status,
        time_ms,
        memory_mb,
        public_passed_count,
        len(public_results),
    )

    return SubmitResponse(
        all_passed=all_passed,
        passed_count=public_passed_count,
        total_count=len(public_results),
        status=status,
        time_ms=time_ms,
        memory_mb=memory_mb,
        results=public_results,
    )
