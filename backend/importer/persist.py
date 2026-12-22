"""Persistência transacional de exercícios importados."""

from __future__ import annotations

import time
from dataclasses import dataclass

from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select

import database
from importer.mapping import MappedExercise
from models import Problem, TestCase

SOURCE_EXERCISM = "exercism"
_LOCK_BACKOFFS = (0.0, 0.1, 0.2)
_MAX_LOCK_ATTEMPTS = 3


@dataclass
class PersistOutcome:
    result: str
    created: int
    updated: int
    removed: int
    reason: str | None = None


def is_lock_error(exc: OperationalError) -> bool:
    """Identifica apenas erros `OperationalError` de contenção de lock SQLite."""
    detail = str(exc.orig).lower() if exc.orig is not None else str(exc).lower()
    return "database is locked" in detail or "database table is locked" in detail


def _persist_in_transaction(
    session: Session, mapped: MappedExercise
) -> PersistOutcome:
    """Upsert de um exercício dentro de uma transação já iniciada."""
    problem = session.exec(
        select(Problem).where(Problem.slug == mapped.slug)
    ).first()
    if problem is not None and problem.source != SOURCE_EXERCISM:
        return PersistOutcome(
            result="skipped",
            created=0,
            updated=0,
            removed=0,
            reason="conflito de slug com problema manual",
        )

    created = 0
    updated = 0
    removed = 0
    if problem is None:
        result = "imported"
        problem = Problem(
            slug=mapped.slug,
            title=mapped.title,
            description=mapped.description,
            difficulty=mapped.difficulty,
            source=SOURCE_EXERCISM,
        )
        session.add(problem)
        session.flush()
    else:
        result = "updated"
        problem.title = mapped.title
        problem.description = mapped.description
        problem.difficulty = mapped.difficulty

    existing_cases = session.exec(
        select(TestCase).where(
            TestCase.problem_id == problem.id,
            TestCase.source_uuid.is_not(None),
        )
    ).all()
    existing_by_uuid = {case.source_uuid: case for case in existing_cases}
    mapped_uuids = {case.source_uuid for case in mapped.cases}

    for mapped_case in mapped.cases:
        current = existing_by_uuid.get(mapped_case.source_uuid)
        if current is None:
            session.add(
                TestCase(
                    problem_id=problem.id,
                    source_uuid=mapped_case.source_uuid,
                    stdin=mapped_case.stdin,
                    expected_output=mapped_case.expected_output,
                    is_public=mapped_case.is_public,
                    context_description=mapped_case.context_description,
                )
            )
            created += 1
        else:
            current.stdin = mapped_case.stdin
            current.expected_output = mapped_case.expected_output
            current.is_public = mapped_case.is_public
            current.context_description = mapped_case.context_description
            updated += 1

    # Casos manuais (source_uuid IS NULL) nunca entram em existing_by_uuid.
    for source_uuid, case in existing_by_uuid.items():
        if source_uuid not in mapped_uuids:
            session.delete(case)
            removed += 1

    return PersistOutcome(
        result=result, created=created, updated=updated, removed=removed
    )


def persist_exercise(mapped: MappedExercise, engine=None) -> PersistOutcome:
    """Upsert atômico por exercício, com retry limitado para lock SQLite."""
    target = database.engine if engine is None else engine
    for attempt in range(_MAX_LOCK_ATTEMPTS):
        if attempt:
            time.sleep(_LOCK_BACKOFFS[attempt])
        try:
            with Session(target) as session, session.begin():
                return _persist_in_transaction(session, mapped)
        except OperationalError as exc:
            if not is_lock_error(exc) or attempt == _MAX_LOCK_ATTEMPTS - 1:
                raise
    raise RuntimeError("tentativas de persistência esgotadas")
