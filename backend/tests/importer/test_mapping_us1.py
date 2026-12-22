"""Testes unitários de mapeamento básico da US1 (T012)."""

from __future__ import annotations

from pathlib import Path

import pytest

from importer.canonical import CanonicalDataError, parse_canonical_data
from importer.mapping import map_exercise

FIXTURES = Path(__file__).parent / "fixtures" / "exercism" / "exercises"


def _map(slug: str):
    canonical = (FIXTURES / slug / "canonical-data.json").read_text(encoding="utf-8")
    description_path = FIXTURES / slug / "description.md"
    description = (
        description_path.read_text(encoding="utf-8")
        if description_path.exists()
        else ""
    )
    return map_exercise(parse_canonical_data(slug, canonical), description)


@pytest.mark.parametrize(("slug", "title"), [("two-fer", "Two Fer"), ("leap", "Leap")])
def test_title_difficulty_and_verbatim_description(slug: str, title: str) -> None:
    mapped = _map(slug)
    expected_description = (
        FIXTURES / slug / "description.md"
    ).read_text(encoding="utf-8")

    assert mapped.slug == slug
    assert mapped.title == title
    assert mapped.difficulty == "medio"
    # US3: bloco de I/O precede o description.md verbatim.
    assert mapped.description.startswith("## Entrada e Saída (SandCode)\n")
    assert mapped.description.endswith("\n\n---\n\n" + expected_description)


def test_description_block_only_when_file_absent() -> None:
    mapped = _map("missing-description")

    assert mapped.description.startswith("## Entrada e Saída (SandCode)\n")
    assert "---" not in mapped.description
    assert len(mapped.cases) == 2


def test_mapped_cases_use_canonical_json_and_source_fields() -> None:
    leap = _map("leap")

    assert len(leap.cases) == 9
    first = leap.cases[0]
    assert first.source_uuid == "6466b30d-519c-438e-935d-388224ab5223"
    assert first.stdin == '{"year":2015}'
    assert first.expected_output == "false"
    assert (
        first.context_description
        == "year not divisible by 4 is not a leap year"
    )
    assert [case.is_public for case in leap.cases] == [True] * 3 + [False] * 6

    two_fer = _map("two-fer")
    assert two_fer.cases[0].stdin == '{"name":null}'
    assert two_fer.cases[0].expected_output == '"One for you, one for me."'
    assert two_fer.cases[1].stdin == '{"name":"Alice"}'

    expected_null = _map("expected-null")
    assert expected_null.cases[0].expected_output == "null"


def test_expected_error_cases_are_excluded_from_mapping() -> None:
    mapped = _map("expected-error")

    assert [case.source_uuid for case in mapped.cases] == [
        "ee-1",
        "ee-3",
        "ee-4",
        "ee-5",
    ]
    assert mapped.cases[2].expected_output == '{"code":200,"error":"none"}'


@pytest.mark.parametrize(
    "slug", ["malformed-json", "malformed-structure", "duplicate-uuid"]
)
def test_canonical_data_error_propagates(slug: str) -> None:
    with pytest.raises(CanonicalDataError):
        _map(slug)
