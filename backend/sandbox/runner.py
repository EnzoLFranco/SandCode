"""Executor do sandbox Docker e parsing defensivo do envelope de métricas.

Todas as chamadas a `subprocess` do backend ficam confinadas a este módulo
(Princípio I). O comando `docker run` mantém exatamente as restrições de
isolamento já existentes; o wrapper em `/sandbox/wrapper.py` executa o código
do usuário e emite um envelope JSON com stdout/stderr/exit_code/time_ms/
memory_mb.
"""

from __future__ import annotations

import json
import logging
import math
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 5
DOCKER_OVERHEAD_SECONDS = 10
SANDBOX_IMAGE = "plataforma-exercicios-sandbox"
SANDBOX_SHARED_VOLUME = os.getenv("SANDBOX_SHARED_VOLUME")
SANDBOX_SHARED_VOLUME_PATH = "/sandbox-workspace"
SANDBOX_MEMORY = "128m"
SANDBOX_CPUS = "0.5"
SANDBOX_PIDS_LIMIT = "64"
WRAPPER_PATH = "/sandbox/wrapper.py"
SOLUTION_PATH = "/sandbox/solucao.py"

TIMEOUT_MESSAGE = f"Tempo limite de {TIMEOUT_SECONDS}s excedido."
SANDBOX_UNAVAILABLE_MESSAGE = "Sandbox indisponível"
EXECUTION_ERROR_MESSAGE = "Não foi possível obter o resultado da execução no sandbox."


class SandboxUnavailableError(RuntimeError):
    """Erro padronizado de infraestrutura, sem informações do host."""

    def __init__(self) -> None:
        super().__init__(SANDBOX_UNAVAILABLE_MESSAGE)


@dataclass(frozen=True)
class ExecutionResult:
    """Resultado tipado de uma execução no sandbox (data-model.md)."""

    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool
    time_ms: int | None
    memory_mb: float | None
    status: str


def _timeout_result(exit_code: int) -> ExecutionResult:
    return ExecutionResult(
        stdout="",
        stderr=TIMEOUT_MESSAGE,
        exit_code=exit_code,
        timed_out=True,
        time_ms=5000,
        memory_mb=None,
        status="timeout",
    )


def _error_result(exit_code: int) -> ExecutionResult:
    return ExecutionResult(
        stdout="",
        stderr=EXECUTION_ERROR_MESSAGE,
        exit_code=exit_code,
        timed_out=False,
        time_ms=None,
        memory_mb=None,
        status="error",
    )


def _parse_envelope(raw_stdout: str) -> ExecutionResult | None:
    """Valida defensivamente o envelope JSON emitido pelo wrapper.

    Retorna `None` quando o envelope está ausente ou malformado; nesse caso o
    chamador aplica o fallback de timeout/erro.
    """
    text = raw_stdout.strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    required_fields = ("stdout", "stderr", "exit_code", "time_ms", "memory_mb")
    if any(field not in data for field in required_fields):
        return None

    stdout = data["stdout"]
    stderr = data["stderr"]
    exit_code = data["exit_code"]
    time_ms = data["time_ms"]
    memory_mb = data["memory_mb"]

    if not isinstance(stdout, str) or not isinstance(stderr, str):
        return None
    if isinstance(exit_code, bool) or not isinstance(exit_code, int):
        return None
    if (
        isinstance(time_ms, bool)
        or not isinstance(time_ms, int)
        or time_ms < 0
    ):
        return None
    if memory_mb is not None:
        if isinstance(memory_mb, bool) or not isinstance(memory_mb, (int, float)):
            return None
        memory_value = float(memory_mb)
        if not math.isfinite(memory_value):
            return None
        memory_mb = round(max(0.0, min(128.0, memory_value)), 1)

    return ExecutionResult(
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        timed_out=False,
        time_ms=time_ms,
        memory_mb=memory_mb,
        status="completed",
    )


def _build_docker_command(script_path: str) -> list[str]:
    """Monta o comando `docker run` preservando todas as restrições atuais."""
    if SANDBOX_SHARED_VOLUME:
        # O volume é montado em /sandbox-workspace tanto no backend quanto no
        # sandbox, então o caminho gravado pelo backend já é o caminho visto
        # pelo wrapper dentro do container.
        solution_path_in_container = script_path
        script_mount = [
            "-v",
            f"{SANDBOX_SHARED_VOLUME}:{SANDBOX_SHARED_VOLUME_PATH}:ro",
        ]
    else:
        solution_path_in_container = SOLUTION_PATH
        script_mount = ["-v", f"{script_path}:{SOLUTION_PATH}:ro"]

    return [
        "docker",
        "run",
        "-i",
        "--rm",
        "--network",
        "none",
        "--memory",
        SANDBOX_MEMORY,
        "--memory-swap",
        SANDBOX_MEMORY,  # =memory -> desativa swap
        "--cpus",
        SANDBOX_CPUS,
        "--pids-limit",
        SANDBOX_PIDS_LIMIT,
        "--read-only",
        "--tmpfs",
        "/tmp:rw,size=16m",
        "--security-opt",
        "no-new-privileges",
        "--cap-drop",
        "ALL",
        "--user",
        "1000:1000",
        *script_mount,
        "--workdir",
        "/sandbox",
        SANDBOX_IMAGE,
        "timeout",
        "-s",
        "KILL",
        str(TIMEOUT_SECONDS),
        "python3",
        WRAPPER_PATH,
        solution_path_in_container,
    ]


def run_python(code: str, stdin: str = "") -> ExecutionResult:
    """Executa código Python no container isolado e retorna o resultado tipado.

    Levanta `SandboxUnavailableError` (mensagem genérica, sem paths/host) quando
    o Docker não está disponível ou o container não consegue iniciar.
    """
    if shutil.which("docker") is None:
        logger.warning("sandbox indisponível: docker não encontrado")
        raise SandboxUnavailableError()

    temp_dir = SANDBOX_SHARED_VOLUME_PATH if SANDBOX_SHARED_VOLUME else None
    with tempfile.TemporaryDirectory(dir=temp_dir) as tmpdir:
        # TemporaryDirectory cria o diretório com modo 0700. No modo com volume
        # compartilhado ele é lido pelo sandbox, que roda como UID 1000.
        os.chmod(tmpdir, 0o755)
        script_path = os.path.join(tmpdir, "solucao.py")
        with open(script_path, "w", encoding="utf-8") as script_file:
            script_file.write(code)
        os.chmod(script_path, 0o444)

        docker_cmd = _build_docker_command(script_path)
        started_at = time.monotonic()
        try:
            completed = subprocess.run(
                docker_cmd,
                input=stdin,
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS + DOCKER_OVERHEAD_SECONDS,
            )
        except subprocess.TimeoutExpired:
            # Timeout do próprio `docker run` (ex.: daemon travado).
            logger.warning(
                "execução no sandbox excedeu o tempo limite do docker run"
            )
            return _timeout_result(exit_code=-1)
        except OSError as exc:
            logger.error(
                "sandbox indisponível: falha ao iniciar processo (%s)",
                type(exc).__name__,
            )
            raise SandboxUnavailableError() from None
        elapsed_seconds = time.monotonic() - started_at

    if completed.returncode == 125:
        # Código de erro do `docker run` (daemon/imagem/container não iniciou).
        logger.error(
            "sandbox indisponível: falha ao iniciar container (returncode=125)"
        )
        raise SandboxUnavailableError()

    # 124 é o código do `timeout` ao expirar o limite. 137 (SIGKILL) pode ser
    # timeout ou OOM kill; só é timeout se o tempo decorrido alcançou o limite
    # de 5s (research.md R4).
    timed_out = completed.returncode == 124 or (
        completed.returncode == 137 and elapsed_seconds >= TIMEOUT_SECONDS
    )
    if timed_out:
        result = _timeout_result(exit_code=137)
        logger.warning(
            "execução no sandbox encerrada por timeout: "
            "status=%s time_ms=%s memory_mb=%s",
            result.status,
            result.time_ms,
            result.memory_mb,
        )
        return result

    result = _parse_envelope(completed.stdout or "")
    if result is not None:
        logger.info(
            "execução no sandbox concluída: status=%s time_ms=%s memory_mb=%s",
            result.status,
            result.time_ms,
            result.memory_mb,
        )
        return result

    logger.warning(
        "execução no sandbox sem envelope de métricas: "
        "returncode=%s status=error",
        completed.returncode,
    )
    return _error_result(exit_code=completed.returncode)


def check_sandbox_health() -> dict[str, str]:
    """Verifica disponibilidade do Docker e da imagem do sandbox."""
    if shutil.which("docker") is None:
        return {
            "status": "degraded",
            "sandbox": "docker não instalado/não está no PATH",
        }
    try:
        check = subprocess.run(
            ["docker", "image", "inspect", SANDBOX_IMAGE],
            capture_output=True,
            text=True,
        )
    except OSError:
        return {
            "status": "degraded",
            "sandbox": "docker não instalado/não está no PATH",
        }
    if check.returncode != 0:
        return {
            "status": "degraded",
            "sandbox": (
                f"imagem '{SANDBOX_IMAGE}' não encontrada — rode "
                "`docker build -t plataforma-exercicios-sandbox ./sandbox`"
            ),
        }
    return {"status": "ok", "sandbox": "pronto"}
