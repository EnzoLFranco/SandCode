"""Fixtures compartilhadas dos testes do backend.

Garante path de importação quando o pytest é executado a partir de `backend/`,
fornece banco SQLite temporário isolado por teste, `TestClient` da aplicação
e um mock determinístico do runner do sandbox.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database  # noqa: E402
from sandbox import runner as sandbox_runner  # noqa: E402
from sandbox.runner import ExecutionResult  # noqa: E402

RunnerBehavior = ExecutionResult | BaseException | Callable[[str, str], ExecutionResult]


class RunnerMock:
    """Mock controlável e determinístico de `sandbox.runner.run_python`."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.queue: list[RunnerBehavior] = []
        self.error: BaseException | None = None
        self.default = ExecutionResult(
            stdout="",
            stderr="",
            exit_code=0,
            timed_out=False,
            time_ms=10,
            memory_mb=16.0,
            status="completed",
        )

    def set_results(self, *results: RunnerBehavior) -> None:
        """Define resultados/erros retornados em sequência (FIFO)."""
        self.queue = list(results)

    def set_error(self, error: BaseException) -> None:
        """Faz toda chamada ao runner levantar `error`."""
        self.error = error

    def reset(self) -> None:
        self.calls.clear()
        self.queue.clear()
        self.error = None

    def __call__(self, code: str, stdin: str = "") -> ExecutionResult:
        self.calls.append((code, stdin))
        if self.error is not None:
            raise self.error
        behavior: RunnerBehavior = self.queue.pop(0) if self.queue else self.default
        if isinstance(behavior, BaseException):
            raise behavior
        if callable(behavior):
            return behavior(code, stdin)
        return behavior


@pytest.fixture
def db_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Cria um SQLite temporário isolado e aponta `database.engine` para ele."""
    db_path = tmp_path / "test.db"
    test_engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    database.configure_sqlite_engine(test_engine)
    monkeypatch.setattr(database, "engine", test_engine)
    database.create_db_and_tables()
    try:
        yield test_engine
    finally:
        SQLModel.metadata.drop_all(test_engine)
        test_engine.dispose()


@pytest.fixture
def db_session(db_engine) -> Generator[Session, None, None]:
    """Sessão SQLModel ligada ao banco temporário do teste."""
    with Session(db_engine) as session:
        yield session


@pytest.fixture
def client(db_engine) -> Generator[TestClient, None, None]:
    """`TestClient` da aplicação FastAPI usando o banco temporário."""
    from main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def runner_mock(monkeypatch: pytest.MonkeyPatch) -> RunnerMock:
    """Substitui `sandbox.runner.run_python` por um mock determinístico."""
    mock = RunnerMock()
    monkeypatch.setattr(sandbox_runner, "run_python", mock)
    return mock
