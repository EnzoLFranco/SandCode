"""Persistência transacional de exercícios importados."""

from __future__ import annotations

from dataclasses import dataclass

from sqlmodel import Session, select

import database
from importer.mapping import MappedExercise
from models import Problem, TestCase

SOURCE_EXERCISM = "exercism"


@dataclass
class PersistOutcome:
    result: str
    created: int
    updated: int
    removed: int
    reason: str | None = None


def persist_exercise(mapped: MappedExercise, engine=None) -> PersistOutcome:
    """Upsert de um exercício em uma única transação (rollback total em erro)."""
    target = database.engine if engine is None else engine
    with Session(target) as session, session.begin():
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

    return PersistOutcome(result=result, created=created, updated=updated, removed=0)
