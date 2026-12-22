"""Mapeamento de exercícios parseados para Problem/TestCase."""

from __future__ import annotations

from dataclasses import dataclass

from importer.canonical import ParsedExercise
from importer.serialize import canonical_json


@dataclass(frozen=True)
class MappedCase:
    source_uuid: str
    stdin: str
    expected_output: str
    is_public: bool
    context_description: str


@dataclass(frozen=True)
class MappedExercise:
    slug: str
    title: str
    difficulty: str
    description: str
    cases: list[MappedCase]


def humanize_slug(slug: str) -> str:
    """Converte slug em título humanizado (ex.: `two-fer` -> `Two Fer`)."""
    return slug.replace("-", " ").title()


def map_exercise(parsed: ParsedExercise, description_md: str = "") -> MappedExercise:
    """Mapeia um exercício parseado para a representação pronta para persistência."""
    return MappedExercise(
        slug=parsed.slug,
        title=humanize_slug(parsed.slug),
        difficulty="medio",
        description=description_md,
        cases=[
            MappedCase(
                source_uuid=case.uuid,
                stdin=canonical_json(case.input),
                expected_output=canonical_json(case.expected),
                is_public=False,  # placeholder até a regra de visibilidade da US2
                context_description=case.context_description,
            )
            for case in parsed.cases
        ],
    )
