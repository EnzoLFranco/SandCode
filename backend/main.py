"""
API da plataforma local de exercícios de programação.

Fase 1: endpoint /execute que roda um código Python isolado com timeout.
Fase 2: endpoint /submit que roda o código contra uma lista de casos de
        teste (input + output esperado) e retorna pass/fail por caso.
Fase 3: banco de dados (SQLite) com problemas, casos de teste e
        histórico de submissões. Endpoints /problems/*.
Fase 5: execução roda dentro de um container Docker efêmero, isolado
        (sem rede, memória/CPU/processos limitados, filesystem
        somente-leitura, usuário sem privilégios).

Rodar localmente (primeira vez):
    pip install -r requirements.txt
    docker build -t plataforma-exercicios-sandbox ./sandbox
    python seed.py
    uvicorn main:app --reload

Testar /execute:
    curl -X POST http://127.0.0.1:8000/execute \
      -H "Content-Type: application/json" \
      -d '{"code": "print(1 + 1)"}'

Testar /submit (casos de teste soltos, sem usar o banco):
    curl -X POST http://127.0.0.1:8000/submit \
      -H "Content-Type: application/json" \
      -d '{
            "code": "a, b = map(int, input().split()); print(a + b)",
            "test_cases": [
              {"stdin": "2 3", "expected_output": "5"}
            ]
          }'

Testar /problems (listar e resolver problemas do banco):
    curl http://127.0.0.1:8000/problems
    curl http://127.0.0.1:8000/problems/soma-de-dois-numeros
    curl -X POST http://127.0.0.1:8000/problems/soma-de-dois-numeros/submit \
      -H "Content-Type: application/json" \
      -d '{"code": "a, b = map(int, input().split()); print(a + b)"}'
"""

import os
import shutil
import subprocess
import tempfile

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlmodel import Session, select

from database import create_db_and_tables, get_session
from models import Problem, Submission

app = FastAPI(title="Plataforma de Exercícios - API")

# Libera acesso do frontend local (ex: React rodando em outra porta)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    # Cria as tabelas se ainda não existirem (não substitui o seed.py,
    # que popula os dados iniciais).
    create_db_and_tables()


# Tempo máximo (em segundos) que um código pode rodar antes de ser
# interrompido. Evita que um loop infinito trave o servidor.
TIMEOUT_SECONDS = 5

# --- Configuração do sandbox Docker -----------------------------------
SANDBOX_IMAGE = "plataforma-exercicios-sandbox"
SANDBOX_MEMORY = "128m"       # RAM máxima por execução
SANDBOX_CPUS = "0.5"          # metade de um núcleo
SANDBOX_PIDS_LIMIT = "64"     # evita fork bombs
# Margem extra além do TIMEOUT_SECONDS pro comando `docker run` em si
# (subir/derrubar o container tem um custo fixo de tempo).
DOCKER_OVERHEAD_SECONDS = 10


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


class ProblemSummary(BaseModel):
    id: int
    slug: str
    title: str
    difficulty: str


class ProblemExample(BaseModel):
    stdin: str
    expected_output: str


class ProblemDetail(BaseModel):
    id: int
    slug: str
    title: str
    description: str
    difficulty: str
    examples: list[ProblemExample]  # só os casos de teste públicos


class ProblemSubmitRequest(BaseModel):
    code: str


def _run_python(code: str, stdin: str) -> dict:
    """
    Executa um código Python dentro de um container Docker efêmero e
    devolve um dict com stdout, stderr, exit_code e timed_out.

    Restrições aplicadas ao container:
      --network none        -> sem acesso à rede (nem à internet, nem à
                                própria API)
      --memory / --cpus      -> limite de RAM e CPU por execução
      --pids-limit            -> evita fork bomb (processo criando
                                processos infinitamente)
      --read-only + --tmpfs   -> filesystem raiz travado; só um /tmp
                                pequeno e temporário pode ser escrito
      --user 1000:1000        -> roda como usuário sem privilégios,
                                nunca como root
      --cap-drop ALL           -> remove capacidades do Linux que
                                permitiriam escalar privilégios
      timeout -s KILL ...       -> mata o processo Python se ele passar
                                do tempo limite, mesmo dentro do container
    """
    if shutil.which("docker") is None:
        return {
            "stdout": "",
            "stderr": (
                "Docker não encontrado nesta máquina. Instale o Docker "
                "e rode `docker build -t plataforma-exercicios-sandbox "
                "./sandbox` antes de usar a plataforma."
            ),
            "exit_code": -1,
            "timed_out": False,
        }

    with tempfile.TemporaryDirectory() as tmpdir:
        script_path = os.path.join(tmpdir, "solucao.py")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(code)
        os.chmod(script_path, 0o444)  # somente leitura, nem o próprio dono escreve

        docker_cmd = [
            "docker", "run", "--rm",
            "--network", "none",
            "--memory", SANDBOX_MEMORY,
            "--memory-swap", SANDBOX_MEMORY,  # =memory -> desativa swap
            "--cpus", SANDBOX_CPUS,
            "--pids-limit", SANDBOX_PIDS_LIMIT,
            "--read-only",
            "--tmpfs", "/tmp:rw,size=16m",
            "--security-opt", "no-new-privileges",
            "--cap-drop", "ALL",
            "--user", "1000:1000",
            "-v", f"{script_path}:/sandbox/solucao.py:ro",
            "--workdir", "/sandbox",
            SANDBOX_IMAGE,
            "timeout", "-s", "KILL", str(TIMEOUT_SECONDS),
            "python3", "solucao.py",
        ]

        try:
            result = subprocess.run(
                docker_cmd,
                input=stdin,
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS + DOCKER_OVERHEAD_SECONDS,
            )
        except subprocess.TimeoutExpired:
            # Isso só deveria acontecer se o próprio `docker run` travar
            # (ex: daemon sobrecarregado) — o `timeout` de dentro do
            # container já devia ter matado o processo antes disso.
            return {
                "stdout": "",
                "stderr": f"Tempo limite de {TIMEOUT_SECONDS}s excedido.",
                "exit_code": -1,
                "timed_out": True,
            }

        # O comando `timeout` do coreutils retorna 137 (128 + SIGKILL)
        # quando precisa matar o processo por estourar o tempo.
        timed_out = result.returncode == 137
        return {
            "stdout": result.stdout,
            "stderr": (
                f"Tempo limite de {TIMEOUT_SECONDS}s excedido."
                if timed_out
                else result.stderr
            ),
            "exit_code": result.returncode,
            "timed_out": timed_out,
        }


@app.get("/health")
def health() -> dict:
    """
    Confirma que a API está de pé e que o ambiente de execução (Docker +
    imagem sandbox) está pronto pra rodar código.
    """
    if shutil.which("docker") is None:
        return {"status": "degraded", "sandbox": "docker não instalado/não está no PATH"}

    check = subprocess.run(
        ["docker", "image", "inspect", SANDBOX_IMAGE],
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        return {
            "status": "degraded",
            "sandbox": (
                f"imagem '{SANDBOX_IMAGE}' não encontrada — rode "
                "`docker build -t plataforma-exercicios-sandbox ./sandbox`"
            ),
        }

    return {"status": "ok", "sandbox": "pronto"}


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


@app.get("/problems", response_model=list[ProblemSummary])
def list_problems(session: Session = Depends(get_session)) -> list[Problem]:
    """Lista todos os problemas cadastrados (sem enunciado completo)."""
    return session.exec(select(Problem)).all()


@app.get("/problems/{slug}", response_model=ProblemDetail)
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


@app.post("/problems/{slug}/submit", response_model=SubmitResponse)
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
        results=results,
    )