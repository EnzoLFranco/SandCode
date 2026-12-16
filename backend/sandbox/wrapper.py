#!/usr/bin/env python3
"""Wrapper de execução e coleta de métricas dentro do sandbox.

Executa `/sandbox/solucao.py` no próprio processo, captura stdout/stderr em
nível de descritor de arquivo (redirecionando para arquivos temporários em
`/tmp`) e emite um único envelope JSON no stdout original com:

    stdout, stderr, exit_code, time_ms, memory_mb

Usa apenas a biblioteca padrão (sem rede, sem subprocessos, sem dependências
externas) e não altera nenhuma restrição do container (Princípio I).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback

try:  # pragma: no cover - disponível no Linux do container
    import resource
except ImportError:  # pragma: no cover - host Windows / não-Linux
    resource = None  # type: ignore[assignment]

MEMORY_LIMIT_MIB = 128.0
DEFAULT_SOLUTION_PATH = "/sandbox/solucao.py"


def _memory_mib() -> float:
    """Pico de RSS do processo em MiB, 1 casa decimal, limitado a [0, 128]."""
    if resource is None:
        raise RuntimeError("resource.getrusage indisponível nesta plataforma")
    ru_maxrss_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    mib = ru_maxrss_kib / 1024.0
    return round(min(MEMORY_LIMIT_MIB, max(0.0, mib)), 1)


def _safe_flush(stream) -> None:
    try:
        stream.flush()
    except Exception:
        pass


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]


def _capture_dir() -> str | None:
    # No container somente /tmp é gravável (tmpfs); em hosts de teste que não
    # possuem /tmp, usa o diretório temporário padrão do sistema.
    return "/tmp" if os.path.isdir("/tmp") else None


def _execute_user_code(source: str, filename: str) -> tuple[int, int]:
    """Compila/executa o código do usuário; retorna (exit_code, time_ms)."""
    namespace = {
        "__name__": "__main__",
        "__file__": filename,
        "__package__": None,
        "__doc__": None,
    }
    sys.argv = [filename]
    start = time.perf_counter()
    exit_code = 0
    try:
        code_object = compile(source, filename, "exec")
        exec(code_object, namespace, namespace)
    except SystemExit as exc:
        code = exc.code
        if code is None:
            exit_code = 0
        elif isinstance(code, int):
            exit_code = code
        else:
            sys.stderr.write(f"{code}\n")
            exit_code = 1
    except SyntaxError:
        traceback.print_exc()
        exit_code = 1
    except BaseException:
        traceback.print_exc()
        exit_code = 1
    finally:
        elapsed_seconds = time.perf_counter() - start
        time_ms = max(0, round(elapsed_seconds * 1000))
    return exit_code, int(time_ms)


def run(solution_path: str = DEFAULT_SOLUTION_PATH) -> int:
    """Executa a solução e escreve o envelope JSON no stdout original."""
    original_stdout_fd = os.dup(1)
    original_stderr_fd = os.dup(2)

    stdout_text = ""
    stderr_text = ""
    exit_code = 1
    time_ms = 0
    memory_mb: float | None = None

    try:
        with tempfile.TemporaryFile(
            mode="w+b", dir=_capture_dir()
        ) as out_file, tempfile.TemporaryFile(
            mode="w+b", dir=_capture_dir()
        ) as err_file:
            _safe_flush(sys.stdout)
            _safe_flush(sys.stderr)
            os.dup2(out_file.fileno(), 1)
            os.dup2(err_file.fileno(), 2)

            try:
                try:
                    with open(solution_path, "r", encoding="utf-8") as source_file:
                        source = source_file.read()
                except OSError:
                    traceback.print_exc()
                    exit_code = 1
                else:
                    exit_code, time_ms = _execute_user_code(
                        source, solution_path
                    )
            finally:
                try:
                    memory_mb = _memory_mib()
                except Exception:
                    memory_mb = None
                _safe_flush(sys.stdout)
                _safe_flush(sys.stderr)
                os.dup2(original_stdout_fd, 1)
                os.dup2(original_stderr_fd, 2)

            out_file.seek(0)
            stdout_text = out_file.read().decode("utf-8", errors="replace")
            err_file.seek(0)
            stderr_text = err_file.read().decode("utf-8", errors="replace")

        envelope = {
            "stdout": stdout_text,
            "stderr": stderr_text,
            "exit_code": int(exit_code),
            "time_ms": int(time_ms),
            "memory_mb": memory_mb,
        }
        payload = (
            json.dumps(envelope, ensure_ascii=False) + "\n"
        ).encode("utf-8")
        _write_all(original_stdout_fd, payload)
        return 0
    finally:
        os.close(original_stdout_fd)
        os.close(original_stderr_fd)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    solution_path = args[0] if args else DEFAULT_SOLUTION_PATH
    return run(solution_path)


if __name__ == "__main__":
    raise SystemExit(main())
