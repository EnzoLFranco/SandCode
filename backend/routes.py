"""Rotas da API da plataforma de exercícios."""

from __future__ import annotations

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
    SubmitRequest,
    SubmitResponse,
    TestCaseResult,
)

router = APIRouter()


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
    return ExecuteResponse(
        stdout=result.stdout,
        stderr=result.stderr,
        exit_code=result.exit_code,
        timed_out=result.timed_out,
    )


@router.post("/submit", response_model=SubmitResponse)
def submit_code(req: SubmitRequest) -> SubmitResponse:
    """
    Roda o código contra cada caso de teste e compara o output real com
    o esperado. A comparação ignora espaços/quebras de linha nas pontas
    (.strip()), que é o padrão usado por plataformas como o LeetCode.
    """
    results: list[TestCaseResult] = []

    for case in req.test_cases:
        run = runner.run_python(req.code, case.stdin)
        actual = run.stdout.strip()
        expected = case.expected_output.strip()
        passed = (not run.timed_out) and run.exit_code == 0 and actual == expected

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

    passed_count = sum(1 for r in results if r.passed)
    return SubmitResponse(
        all_passed=passed_count == len(results),
        passed_count=passed_count,
        total_count=len(results),
        status="completed",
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
    ocultos), salva o resultado no histórico de submissões, e retorna
    o resultado por caso.
    """
    problem = session.exec(select(Problem).where(Problem.slug == slug)).first()
    if not problem:
        raise HTTPException(status_code=404, detail="Problema não encontrado")

    results: list[TestCaseResult] = []
    for case in problem.test_cases:
        run = runner.run_python(req.code, case.stdin)
        actual = run.stdout.strip()
        expected = case.expected_output.strip()
        passed = (not run.timed_out) and run.exit_code == 0 and actual == expected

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

    passed_count = sum(1 for r in results if r.passed)
    all_passed = passed_count == len(results)

    # Salva o histórico da tentativa
    submission = Submission(
        problem_id=problem.id,
        code=req.code,
        passed_count=passed_count,
        total_count=len(results),
        all_passed=all_passed,
    )
    session.add(submission)
    session.commit()

    return SubmitResponse(
        all_passed=all_passed,
        passed_count=passed_count,
        total_count=len(results),
        status="completed",
        results=results,
    )
