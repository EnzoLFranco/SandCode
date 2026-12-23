"""Verificações constitucionais (Princípios I e II, T043; III, T044)."""

from __future__ import annotations

import ast
import sys
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from importer.cli import main
from sandbox.runner import ExecutionResult

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
IMPORTER_FILES = sorted((BACKEND_DIR / "importer").glob("*.py")) + [
    BACKEND_DIR / "import_exercism.py"
]
EXISTING_RUNTIME_DEPS = {"sqlmodel", "sqlalchemy"}


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    return imported


def _has_print(path: Path) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and (
            (isinstance(node.func, ast.Name) and node.func.id == "print")
            or (isinstance(node.func, ast.Attribute) and node.func.attr == "print")
        ):
            return True
    return False


def test_importer_does_not_import_sandbox_or_subprocess() -> None:
    assert IMPORTER_FILES
    for path in IMPORTER_FILES:
        imported = _imported_roots(path)
        assert "sandbox" not in imported, path
        assert "subprocess" not in imported, path


def test_importer_uses_only_stdlib_and_existing_runtime_deps() -> None:
    internal_modules = {"importer", "database", "models"}
    allowed = (
        set(sys.stdlib_module_names)
        | {"__future__"}
        | EXISTING_RUNTIME_DEPS
        | internal_modules
    )
    for path in IMPORTER_FILES:
        assert _imported_roots(path) <= allowed, path


def test_importer_has_no_print_calls() -> None:
    for path in IMPORTER_FILES:
        assert not _has_print(path), path


@pytest.mark.parametrize(
    "path",
    [
        BACKEND_DIR / "main.py",
        BACKEND_DIR / "routes.py",
        BACKEND_DIR / "schemas.py",
        *sorted(ROOT_DIR.glob("frontend/*.js")),
        *sorted(ROOT_DIR.glob("frontend/*.jsx")),
        *sorted((ROOT_DIR / "frontend" / "src").rglob("*.ts")),
        *sorted((ROOT_DIR / "frontend" / "src").rglob("*.tsx")),
    ],
)
def test_runtime_code_does_not_import_importer_fetch(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    assert "importer.fetch" not in content
    if path.suffix == ".py":
        assert "importer" not in _imported_roots(path)


def test_offline_source_dir_import_and_api_usage(
    db_engine, monkeypatch: pytest.MonkeyPatch, runner_mock
) -> None:
    def forbidden(*_args, **_kwargs):
        raise AssertionError("urlopen não deve ser chamado em modo offline")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    source_dir = Path(__file__).parent / "fixtures" / "exercism"

    assert main(["--exercise", "leap", "--source-dir", str(source_dir)]) == 0
    runner_mock.default = ExecutionResult(
        stdout="false\n",
        stderr="",
        exit_code=0,
        timed_out=False,
        time_ms=10,
        memory_mb=16.0,
        status="completed",
    )

    from main import app

    with TestClient(app) as client:
        detail = client.get("/problems/leap")
        submit = client.post("/problems/leap/submit", json={"code": "print('false')"})
    assert detail.status_code == 200
    assert submit.status_code == 200
