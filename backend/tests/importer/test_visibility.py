"""Testes unitários da regra de visibilidade (T021)."""

from __future__ import annotations

from pathlib import Path

import pytest

from importer.canonical import parse_canonical_data
from importer.mapping import map_exercise, public_count

FIXTURES = Path(__file__).parent / "fixtures" / "exercism" / "exercises"


@pytest.mark.parametrize(
    ("total", "expected"),
    [
        (2, 1),
        (3, 2),
        (4, 2),
        (5, 3),
        (6, 3),
        (7, 3),
        (10, 3),
    ],
)
def test_public_count_for_importable_exercises(total: int, expected: int) -> None:
    assert public_count(total) == expected


@pytest.mark.parametrize("total", [0, 1])
def test_public_count_signals_skip_below_two(total: int) -> None:
    assert public_count(total) == 0


@pytest.mark.parametrize(
    ("slug", "total", "public"),
    [
        ("leap", 9, 3),
        ("two-fer", 3, 2),
        ("nested-cases", 5, 3),
        ("expected-error", 4, 2),
        ("expected-null", 2, 1),
    ],
)
def test_first_public_cases_in_dfs_order(slug: str, total: int, public: int) -> None:
    canonical = (FIXTURES / slug / "canonical-data.json").read_text(encoding="utf-8")
    parsed = parse_canonical_data(slug, canonical)
    mapped = map_exercise(parsed)

    assert len(mapped.cases) == total
    assert [case.is_public for case in mapped.cases] == [True] * public + [False] * (
        total - public
    )
    assert public == public_count(total)


def test_visibility_is_deterministic_on_reexecution() -> None:
    canonical = (FIXTURES / "nested-cases" / "canonical-data.json").read_text(
        encoding="utf-8"
    )
    first = map_exercise(parse_canonical_data("nested-cases", canonical))
    second = map_exercise(parse_canonical_data("nested-cases", canonical))

    assert [(c.source_uuid, c.is_public) for c in first.cases] == [
        (c.source_uuid, c.is_public) for c in second.cases
    ]
    assert [c.source_uuid for c in first.cases if c.is_public] == [
        "nc-1",
        "nc-2",
        "nc-3",
    ]
