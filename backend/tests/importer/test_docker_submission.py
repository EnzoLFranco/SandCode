"""Submissão real no sandbox Docker quando disponível (T049).

Quando o daemon Docker ou a imagem `plataforma-exercicios-sandbox` não estão
disponíveis, o teste é marcado como `skipped` com motivo explícito — nunca
assume sucesso nem substitui o runner por mock.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from importer.cli import main
from models import Problem
from sandbox import runner as sandbox_runner

SOURCE_DIR = Path(__file__).parent / "fixtures" / "exercism"

SOLUTION_LEAP = (
    "import json, sys\n"
    "y = json.loads(sys.stdin.read())['year']\n"
    "print(json.dumps((y % 4 == 0 and y % 100 != 0) or y % 400 == 0, "
    "sort_keys=True, separators=(',', ':')))\n"
)


@pytest.fixture(scope="module")
def docker_sandbox():
    health = sandbox_runner.check_sandbox_health()
    if health["status"] != "ok":
        pytest.skip(f"Sandbox Docker indisponível: {health['sandbox']}")
    return health


def test_real_docker_submission_of_imported_leap(
    docker_sandbox, db_engine, caplog
) -> None:
    assert main(["--exercise", "leap", "--source-dir", str(SOURCE_DIR)]) == 0
    with Session(db_engine) as session:
        problem = session.exec(
            select(Problem).where(Problem.slug == "leap")
        ).one()
        public = [case for case in problem.test_cases if case.is_public]
        hidden = [case for case in problem.test_cases if not case.is_public]
    assert len(public) == 3
    assert len(hidden) == 6

    from main import app

    with TestClient(app) as client:
        detail = client.get("/problems/leap")
        assert detail.status_code == 200
        with caplog.at_level(logging.DEBUG):
            response = client.post(
                "/problems/leap/submit", json={"code": SOLUTION_LEAP}
            )

    assert response.status_code == 200
    body = response.json()
    assert body["all_passed"] is True
    assert body["passed_count"] == 3
    assert body["total_count"] == 3
    assert body["status"] == "completed"
    assert [result["stdin"] for result in body["results"]] == [
        case.stdin for case in public
    ]

    leaked_text = response.text + caplog.text
    for case in hidden:
        assert case.stdin not in leaked_text
        assert case.context_description not in leaked_text
