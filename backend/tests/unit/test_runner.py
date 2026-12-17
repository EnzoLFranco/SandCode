"""Unit tests for the sandbox runner, wrapper and security restrictions."""

from __future__ import annotations

import ast
import json
import logging
import sys
import types
from pathlib import Path

import pytest

from sandbox import runner
from sandbox.runner import SandboxUnavailableError


def test_docker_command_uses_shared_volume_for_script(monkeypatch) -> None:
    monkeypatch.setattr(runner, "SANDBOX_SHARED_VOLUME", "sandcode-sandbox-workspace")

    command = runner._build_docker_command(
        "/sandbox-workspace/tmpabc/solucao.py"
    )

    assert "sandcode-sandbox-workspace:/sandbox-workspace:ro" in command
    assert (
        "/sandbox-workspace/tmpabc/solucao.py:/sandbox/solucao.py:ro"
        not in command
    )
    # O wrapper deve ler o arquivo pelo caminho do volume compartilhado —
    # /sandbox/solucao.py não existe quando se usa o volume.
    assert command[-1] == "/sandbox-workspace/tmpabc/solucao.py"


def test_docker_command_mounts_local_script_without_shared_volume(monkeypatch) -> None:
    monkeypatch.setattr(runner, "SANDBOX_SHARED_VOLUME", None)
    script_path = "/tmp/tmpabc/solucao.py"

    command = runner._build_docker_command(script_path)

    assert f"{script_path}:/sandbox/solucao.py:ro" in command


def test_docker_command_preserves_all_sandbox_restrictions(monkeypatch) -> None:
    """Principle I: every mandatory sandbox restriction remains in place."""
    monkeypatch.setattr(runner, "SANDBOX_SHARED_VOLUME", None)

    command = runner._build_docker_command("/tmp/tmpabc/solucao.py")

    assert command[:4] == ["docker", "run", "-i", "--rm"]

    def assert_flag_value(flag: str, value: str) -> None:
        index = command.index(flag)
        assert command[index + 1] == value

    assert_flag_value("--network", "none")
    assert_flag_value("--memory", "128m")
    assert_flag_value("--memory-swap", "128m")
    assert_flag_value("--cpus", "0.5")
    assert_flag_value("--pids-limit", "64")
    assert_flag_value("--user", "1000:1000")
    assert_flag_value("--cap-drop", "ALL")
    assert_flag_value("--security-opt", "no-new-privileges")

    assert "--read-only" in command
    tmpfs_index = command.index("--tmpfs")
    assert command[tmpfs_index + 1].startswith("/tmp")

    assert command[-7:] == [
        "timeout",
        "-s",
        "KILL",
        "5",
        "python3",
        "/sandbox/wrapper.py",
        "/sandbox/solucao.py",
    ]

    for forbidden in ("--privileged", "--network=host", "--cap-add"):
        assert forbidden not in command


def test_wrapper_imports_are_stdlib_only() -> None:
    wrapper_path = Path(runner.__file__).with_name("wrapper.py")
    tree = ast.parse(wrapper_path.read_text(encoding="utf-8"))

    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    allowed = set(sys.stdlib_module_names) | {"__future__"}
    assert imported
    assert imported <= allowed
    assert "subprocess" not in imported


def test_no_subprocess_usage_outside_runner() -> None:
    backend_dir = Path(runner.__file__).resolve().parents[1]
    runner_path = Path(runner.__file__).resolve()
    ignored_dirs = {"tests", "venv", ".venv", "__pycache__"}

    offenders: list[str] = []
    for path in backend_dir.rglob("*.py"):
        resolved = path.resolve()
        if resolved == runner_path:
            continue
        relative = resolved.relative_to(backend_dir)
        if any(
            part in ignored_dirs or part.startswith(".")
            for part in relative.parts[:-1]
        ):
            continue

        tree = ast.parse(resolved.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "subprocess" or alias.name.startswith(
                        "subprocess."
                    ):
                        offenders.append(f"{relative}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module and (
                    node.module == "subprocess"
                    or node.module.startswith("subprocess.")
                ):
                    offenders.append(f"{relative}: from {node.module}")
            elif isinstance(node, ast.Attribute) and isinstance(
                node.value, ast.Name
            ):
                if node.value.id == "os" and node.attr in {
                    "system",
                    "popen",
                    "spawnl",
                    "spawnv",
                }:
                    offenders.append(f"{relative}: os.{node.attr}")
                elif node.value.id == "asyncio" and node.attr.startswith(
                    "create_subprocess"
                ):
                    offenders.append(f"{relative}: asyncio.{node.attr}")

    assert offenders == []


def test_timeout_fallback_values() -> None:
    result = runner._timeout_result(exit_code=137)

    assert result.timed_out is True
    assert result.time_ms == 5000
    assert result.memory_mb is None
    assert result.status == "timeout"
    assert result.exit_code == 137
    assert result.stdout == ""
    assert result.stderr == runner.TIMEOUT_MESSAGE


def test_error_fallback_values() -> None:
    result = runner._error_result(exit_code=1)

    assert result.timed_out is False
    assert result.time_ms is None
    assert result.memory_mb is None
    assert result.status == "error"
    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == runner.EXECUTION_ERROR_MESSAGE


class _FakeCompleted:
    def __init__(
        self,
        returncode: int = 0,
        stdout: str = "",
        stderr: str = "",
    ) -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _stub_subprocess(
    monkeypatch,
    tmp_path: Path,
    *,
    completed: _FakeCompleted | None = None,
    exc: BaseException | None = None,
    clock: tuple[float, ...] = (100.0, 100.0),
):
    monkeypatch.setattr(runner, "SANDBOX_SHARED_VOLUME", None)
    monkeypatch.setattr(runner.shutil, "which", lambda _: "docker")
    monkeypatch.setattr(runner.os, "chmod", lambda *_: None)

    class _TmpDir:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self) -> str:
            return str(tmp_path)

        def __exit__(self, *args) -> bool:
            return False

    monkeypatch.setattr(runner.tempfile, "TemporaryDirectory", _TmpDir)
    ticks = iter(clock)
    monkeypatch.setattr(
        runner,
        "time",
        types.SimpleNamespace(monotonic=lambda: next(ticks)),
    )

    calls: list[tuple[list[str], dict]] = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        if exc is not None:
            raise exc
        return completed

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    return calls


def test_run_python_parses_valid_envelope(monkeypatch, tmp_path: Path) -> None:
    envelope = json.dumps(
        {
            "stdout": "5\n",
            "stderr": "",
            "exit_code": 0,
            "time_ms": 12,
            "memory_mb": 45.2,
        }
    )
    calls = _stub_subprocess(
        monkeypatch,
        tmp_path,
        completed=_FakeCompleted(returncode=0, stdout=envelope),
    )

    result = runner.run_python("print(5)", "entrada")

    assert result.stdout == "5\n"
    assert result.stderr == ""
    assert result.exit_code == 0
    assert result.timed_out is False
    assert result.time_ms == 12
    assert result.memory_mb == 45.2
    assert result.status == "completed"
    assert calls[0][1]["input"] == "entrada"
    assert calls[0][1]["timeout"] == (
        runner.TIMEOUT_SECONDS + runner.DOCKER_OVERHEAD_SECONDS
    )


def test_run_python_clamps_envelope_memory_to_128(
    monkeypatch, tmp_path: Path
) -> None:
    envelope = json.dumps(
        {
            "stdout": "",
            "stderr": "",
            "exit_code": 0,
            "time_ms": 1,
            "memory_mb": 250.0,
        }
    )
    _stub_subprocess(
        monkeypatch,
        tmp_path,
        completed=_FakeCompleted(returncode=0, stdout=envelope),
    )

    result = runner.run_python("pass")

    assert result.memory_mb == 128.0
    assert result.status == "completed"


def test_run_python_timeout_exit_code_124(monkeypatch, tmp_path: Path) -> None:
    _stub_subprocess(
        monkeypatch,
        tmp_path,
        completed=_FakeCompleted(returncode=124),
        clock=(100.0, 100.2),
    )

    result = runner.run_python("while True: pass")

    assert result.timed_out is True
    assert result.time_ms == 5000
    assert result.memory_mb is None
    assert result.status == "timeout"
    assert result.exit_code == 137


def test_run_python_slow_sigkill_is_timeout(monkeypatch, tmp_path: Path) -> None:
    _stub_subprocess(
        monkeypatch,
        tmp_path,
        completed=_FakeCompleted(returncode=137),
        clock=(100.0, 105.2),
    )

    result = runner.run_python("while True: pass")

    assert result.timed_out is True
    assert result.time_ms == 5000
    assert result.memory_mb is None
    assert result.status == "timeout"
    assert result.exit_code == 137


def test_run_python_fast_sigkill_is_error_not_timeout(
    monkeypatch, tmp_path: Path
) -> None:
    """OOM/kill sem envelope antes de 5s: erro, nunca timeout nem sucesso."""
    _stub_subprocess(
        monkeypatch,
        tmp_path,
        completed=_FakeCompleted(returncode=137),
        clock=(100.0, 100.4),
    )

    result = runner.run_python("x = bytearray(1024 * 1024 * 1024)")

    assert result.timed_out is False
    assert result.time_ms is None
    assert result.memory_mb is None
    assert result.status == "error"
    assert result.exit_code == 137


def test_run_python_missing_envelope_falls_back_to_error(
    monkeypatch, tmp_path: Path
) -> None:
    _stub_subprocess(
        monkeypatch,
        tmp_path,
        completed=_FakeCompleted(returncode=1, stdout="nao-e-json"),
        clock=(100.0, 100.1),
    )

    result = runner.run_python("import os; os._exit(1)")

    assert result.timed_out is False
    assert result.time_ms is None
    assert result.memory_mb is None
    assert result.status == "error"
    assert result.exit_code == 1
    assert result.stderr == runner.EXECUTION_ERROR_MESSAGE


def test_run_python_docker_run_watchdog_timeout(
    monkeypatch, tmp_path: Path
) -> None:
    _stub_subprocess(
        monkeypatch,
        tmp_path,
        exc=runner.subprocess.TimeoutExpired(cmd="docker", timeout=15),
        clock=(100.0, 100.0),
    )

    result = runner.run_python("print(1)")

    assert result.timed_out is True
    assert result.time_ms == 5000
    assert result.memory_mb is None
    assert result.status == "timeout"
    assert result.exit_code == -1


def test_run_python_docker_unavailable_on_returncode_125(
    monkeypatch, tmp_path: Path
) -> None:
    _stub_subprocess(
        monkeypatch,
        tmp_path,
        completed=_FakeCompleted(returncode=125),
        clock=(100.0, 100.1),
    )

    with pytest.raises(SandboxUnavailableError) as exc_info:
        runner.run_python("print(1)")

    assert str(exc_info.value) == "Sandbox indisponível"


def test_run_python_docker_missing_raises_without_host_details(monkeypatch) -> None:
    monkeypatch.setattr(runner.shutil, "which", lambda _: None)

    with pytest.raises(SandboxUnavailableError) as exc_info:
        runner.run_python("print(1)")

    assert str(exc_info.value) == "Sandbox indisponível"


def test_run_python_oserror_raises_without_host_details(
    monkeypatch, tmp_path: Path
) -> None:
    _stub_subprocess(
        monkeypatch,
        tmp_path,
        exc=OSError("C:\\host\\secret\\docker.exe"),
        clock=(100.0, 100.0),
    )

    with pytest.raises(SandboxUnavailableError) as exc_info:
        runner.run_python("print(1)")

    message = str(exc_info.value)
    assert message == "Sandbox indisponível"
    assert "C:" not in message
    assert "secret" not in message


def test_runner_logging_excludes_outputs_and_host_paths(
    monkeypatch, tmp_path: Path, caplog
) -> None:
    envelope = json.dumps(
        {
            "stdout": "SECRET-STDOUT-LEAK",
            "stderr": "SECRET-STDERR-LEAK",
            "exit_code": 0,
            "time_ms": 7,
            "memory_mb": 12.3,
        }
    )
    _stub_subprocess(
        monkeypatch,
        tmp_path,
        completed=_FakeCompleted(returncode=0, stdout=envelope),
    )

    with caplog.at_level(logging.DEBUG):
        result = runner.run_python("print('SECRET-CODE-LEAK')")

    assert result.status == "completed"
    assert "SECRET-STDOUT-LEAK" not in caplog.text
    assert "SECRET-STDERR-LEAK" not in caplog.text
    assert "SECRET-CODE-LEAK" not in caplog.text
    assert str(tmp_path) not in caplog.text
