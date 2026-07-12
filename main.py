"""
API da plataforma local de exercícios de programação.

Fase 1: endpoint /execute que roda um código Python isolado com timeout.
Fase 2: endpoint /submit que roda o código contra uma lista de casos de
        teste (input + output esperado) e retorna pass/fail por caso.

Rodar localmente:
    pip install -r requirements.txt
    uvicorn main:app --reload

Testar /execute:
    curl -X POST http://127.0.0.1:8000/execute \
      -H "Content-Type: application/json" \
      -d '{"code": "print(1 + 1)"}'

Testar /submit:
    curl -X POST http://127.0.0.1:8000/submit \
      -H "Content-Type: application/json" \
      -d '{
            "code": "a, b = map(int, input().split()); print(a + b)",
            "test_cases": [
              {"stdin": "2 3", "expected_output": "5"},
              {"stdin": "10 20", "expected_output": "30"},
              {"stdin": "-1 1", "expected_output": "0"}
            ]
          }'
"""

import os
import subprocess
import tempfile

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="Plataforma de Exercícios - API")

# Libera acesso do frontend local (ex: React rodando em outra porta)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Tempo máximo (em segundos) que um código pode rodar antes de ser
# interrompido. Evita que um loop infinito trave o servidor.
TIMEOUT_SECONDS = 5


class ExecuteRequest(BaseModel):
    code: str
    stdin: str = ""


class ExecuteResponse(BaseModel):
    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool


class TestCase(BaseModel):
    stdin: str = ""
    expected_output: str


class SubmitRequest(BaseModel):
    code: str
    test_cases: list[TestCase]


class TestCaseResult(BaseModel):
    stdin: str
    expected_output: str
    actual_output: str
    passed: bool
    stderr: str
    timed_out: bool


class SubmitResponse(BaseModel):
    all_passed: bool
    passed_count: int
    total_count: int
    results: list[TestCaseResult]


def _run_python(code: str, stdin: str) -> dict:
    """
    Executa um código Python em um processo separado e devolve um dict
    com stdout, stderr, exit_code e timed_out.

    Importante: isso NÃO é um sandbox seguro de verdade (o código roda
    com as mesmas permissões do usuário que executa a API). Serve bem
    pra uso pessoal e local. Se um dia você quiser abrir isso pra outras
    pessoas usarem, é obrigatório isolar melhor (ex: Docker, gVisor,
    ou uma VM descartável por execução).
    """
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8"
    ) as f:
        f.write(code)
        script_path = f.name

    try:
        result = subprocess.run(
            ["python3", script_path],
            input=stdin,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.returncode,
            "timed_out": False,
        }
    except subprocess.TimeoutExpired:
        return {
            "stdout": "",
            "stderr": f"Tempo limite de {TIMEOUT_SECONDS}s excedido.",
            "exit_code": -1,
            "timed_out": True,
        }
    finally:
        os.unlink(script_path)


@app.get("/health")
def health() -> dict:
    """Endpoint simples pra confirmar que a API está de pé."""
    return {"status": "ok"}


@app.post("/execute", response_model=ExecuteResponse)
def execute_code(req: ExecuteRequest) -> ExecuteResponse:
    """Roda um código livre e devolve stdout/stderr/exit code, sem validar nada."""
    result = _run_python(req.code, req.stdin)
    return ExecuteResponse(**result)


@app.post("/submit", response_model=SubmitResponse)
def submit_code(req: SubmitRequest) -> SubmitResponse:
    """
    Roda o código contra cada caso de teste e compara o output real com
    o esperado. A comparação ignora espaços/quebras de linha nas pontas
    (.strip()), que é o padrão usado por plataformas como o LeetCode.
    """
    results: list[TestCaseResult] = []

    for case in req.test_cases:
        run = _run_python(req.code, case.stdin)
        actual = run["stdout"].strip()
        expected = case.expected_output.strip()
        passed = (not run["timed_out"]) and run["exit_code"] == 0 and actual == expected

        results.append(
            TestCaseResult(
                stdin=case.stdin,
                expected_output=case.expected_output,
                actual_output=run["stdout"],
                passed=passed,
                stderr=run["stderr"],
                timed_out=run["timed_out"],
            )
        )

    passed_count = sum(1 for r in results if r.passed)
    return SubmitResponse(
        all_passed=passed_count == len(results),
        passed_count=passed_count,
        total_count=len(results),
        results=results,
    )
