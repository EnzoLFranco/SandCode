"""Testes unitários de parse, achatamento DFS e filtro de erros (T011)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from importer.canonical import CanonicalDataError, parse_canonical_data

FIXTURES = Path(__file__).parent / "fixtures" / "exercism" / "exercises"


def _read(slug: str) -> str:
    return (FIXTURES / slug / "canonical-data.json").read_text(encoding="utf-8")


def test_leap_leaves_and_contexts_preserve_order() -> None:
    parsed = parse_canonical_data("leap", _read("leap"))

    assert parsed.excluded_expected_errors == 0
    assert len(parsed.cases) == 9
    assert [case.uuid for case in parsed.cases] == [
        "6466b30d-519c-438e-935d-388224ab5223",
        "ac227e82-ee82-4a09-9eb6-4f84331ffdb0",
        "4fe9b84c-8e65-489e-970b-856d60b8b78e",
        "7fc6aed7-e63c-48f5-ae05-5fe182f60a5d",
        "78a7848f-9667-4192-ae53-87b30c9a02dd",
        "9d70f938-537c-40a6-ba19-f50739ce8bac",
        "42ee56ad-d3e6-48f1-8e3f-c84078d916fc",
        "57902c77-6fe9-40de-8302-587b5c27121e",
        "c30331f6-f9f6-4881-ad38-8ca8c12520c1",
    ]
    first = parsed.cases[0]
    assert first.description == "year not divisible by 4 is not a leap year"
    assert first.context_description == first.description
    assert first.input == {"year": 2015}
    assert first.expected is False


def test_nested_cases_dfs_order_and_hierarchical_context() -> None:
    parsed = parse_canonical_data("nested-cases", _read("nested-cases"))

    assert [case.uuid for case in parsed.cases] == [
        "nc-1",
        "nc-2",
        "nc-3",
        "nc-4",
        "nc-5",
    ]
    assert [case.context_description for case in parsed.cases] == [
        "grupo externo > grupo intermediário > primeiro caso",
        "grupo externo > grupo intermediário > segundo caso",
        "grupo externo > caso direto",
        "sem descrição no grupo",
        "caso raiz",
    ]
    assert parsed.cases[0].input == {"b": 2, "a": 1}


def test_expected_null_is_accepted() -> None:
    parsed = parse_canonical_data("expected-null", _read("expected-null"))

    assert len(parsed.cases) == 2
    assert parsed.cases[0].expected is None
    assert parsed.cases[0].input == {"value": None}


def test_expected_error_filter_and_error_plus_other_keys() -> None:
    parsed = parse_canonical_data("expected-error", _read("expected-error"))

    assert parsed.excluded_expected_errors == 2
    assert [case.uuid for case in parsed.cases] == ["ee-1", "ee-3", "ee-4", "ee-5"]
    assert parsed.cases[2].expected == {"error": "none", "code": 200}


def test_all_error_and_singleton_case() -> None:
    all_error = parse_canonical_data("all-error", _read("all-error"))
    assert all_error.cases == []
    assert all_error.excluded_expected_errors == 2

    singleton = parse_canonical_data("singleton-case", _read("singleton-case"))
    assert len(singleton.cases) == 1
    assert singleton.excluded_expected_errors == 0


def test_malformed_json_raises_canonical_data_error() -> None:
    with pytest.raises(CanonicalDataError) as exc_info:
        parse_canonical_data("malformed-json", _read("malformed-json"))

    assert "canonical-data.json inválido" in str(exc_info.value)


def test_malformed_structure_without_cases_raises_error() -> None:
    with pytest.raises(CanonicalDataError) as exc_info:
        parse_canonical_data("malformed-structure", _read("malformed-structure"))

    assert "canonical-data.json inválido" in str(exc_info.value)


@pytest.mark.parametrize(
    "payload",
    [
        json.dumps({"cases": "não é lista"}),
        json.dumps({"cases": [{"description": "sem uuid", "input": {}, "expected": 1}]}),
        json.dumps({"cases": [{"uuid": "", "description": "vazio", "input": {}, "expected": 1}]}),
        json.dumps({"cases": [{"uuid": "a", "input": {}, "expected": 1}]}),
        json.dumps({"cases": [{"uuid": "a", "description": "sem input", "expected": 1}]}),
        json.dumps({"cases": [{"uuid": "a", "description": "sem expected", "input": {}}]}),
        json.dumps({"cases": [{"uuid": "a", "description": 123, "input": {}, "expected": 1}]}),
        '{"cases": [{"uuid": "a", "description": "NaN", "input": {"v": NaN}, "expected": 1}]}',
    ],
)
def test_invalid_structures_raise_canonical_data_error(payload: str) -> None:
    with pytest.raises(CanonicalDataError):
        parse_canonical_data("invalido", payload)


def test_duplicate_uuid_raises_canonical_data_error() -> None:
    with pytest.raises(CanonicalDataError) as exc_info:
        parse_canonical_data("duplicate-uuid", _read("duplicate-uuid"))

    assert "uuid duplicado" in str(exc_info.value)
