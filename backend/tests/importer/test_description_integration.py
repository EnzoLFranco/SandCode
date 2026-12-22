"""Testes de integração da descrição adaptada (T027)."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlmodel import Session, select

from importer.cli import main
from models import Problem

FIXTURES = Path(__file__).parent / "fixtures" / "exercism" / "exercises"
SOURCE_DIR = FIXTURES.parent
TITLE = "## Entrada e Saída (SandCode)"


def _import(slug: str, caplog=None) -> int:
    argv = ["--exercise", slug, "--source-dir", str(SOURCE_DIR)]
    if caplog is None:
        return main(argv)
    with caplog.at_level(logging.INFO):
        return main(argv)


def test_two_fer_description_block_plus_verbatim_markdown(db_engine, client) -> None:
    assert _import("two-fer") == 0
    original = (FIXTURES / "two-fer" / "description.md").read_text(encoding="utf-8")

    with Session(db_engine) as session:
        problem = session.exec(
            select(Problem).where(Problem.slug == "two-fer")
        ).one()
        description = problem.description

    assert description.startswith(TITLE + "\n")
    assert description.endswith("\n\n---\n\n" + original)
    block = description[: -len("\n\n---\n\n" + original)]
    assert "Entrada: {\"name\":null}\nSaída: \"One for you, one for me.\"" in block
    assert "One for Bob, one for me." not in block
    assert '{"name":"Bob"}' not in block

    response = client.get("/problems/two-fer")
    assert response.status_code == 200
    body = response.json()
    assert body["description"] == description
    assert [example["stdin"] for example in body["examples"]] == [
        '{"name":null}',
        '{"name":"Alice"}',
    ]


def test_missing_description_warns_and_imports_block_only(db_engine, caplog) -> None:
    exit_code = _import("missing-description", caplog)

    assert exit_code == 0
    assert any(
        record.levelname == "WARNING"
        and record.message == "description.md ausente: slug=missing-description"
        for record in caplog.records
    )
    assert "slug=missing-description resultado=imported" in caplog.text

    with Session(db_engine) as session:
        problem = session.exec(
            select(Problem).where(Problem.slug == "missing-description")
        ).one()

    assert problem.description.startswith(TITLE + "\n")
    assert "---" not in problem.description
    assert "Entrada: {\"value\":1}\nSaída: 1" in problem.description
