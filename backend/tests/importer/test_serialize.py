"""Testes unitários de serialização JSON canônica (T010)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from importer.serialize import canonical_json, parse_json_strict


def _reference(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        0,
        -42,
        3.14,
        "",
        "texto simples",
        "olá, mundo!",
        'aspas "duplas" e \\barra',
        "quebra\nlinha\ttab\rcaractere\x01controle",
        "😀 emoji e ãõç",
        [],
        [1, "a", True, None],
        {},
        {"a": 1},
        {"z": 1, "a": 2, "m": {"y": None, "b": [3, {"d": 4, "c": "olá"}]}},
        {"b": [2, {"z": 1, "a": True}], "a": "olá"},
    ],
)
def test_canonical_json_matches_reference(value: Any) -> None:
    result = canonical_json(value)

    assert result == _reference(value)
    assert "\n" not in result
    assert not result.endswith("\n")


def test_single_line_with_escaped_newline_and_control_chars() -> None:
    value = {"texto": "linha1\nlinha2\t\x00\x1f"}

    result = canonical_json(value)

    assert result == _reference(value)
    assert result.count("\n") == 0
    assert "\\n" in result
    assert "\\t" in result
    assert "\\u0000" in result


def test_unicode_is_emitted_literally() -> None:
    value = {"nome": "João", "emoji": "🚀"}

    result = canonical_json(value)

    assert "João" in result
    assert "🚀" in result
    assert "\\u" not in result


def test_nested_keys_are_sorted_deterministically() -> None:
    first = {"b": [{"z": 1, "a": 2}], "a": {"y": True, "x": None}}
    second = {"a": {"x": None, "y": True}, "b": [{"a": 2, "z": 1}]}

    assert canonical_json(first) == canonical_json(second)
    assert canonical_json(first) == '{"a":{"x":null,"y":true},"b":[{"a":2,"z":1}]}'


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), float("-inf")])
def test_canonical_json_rejects_non_finite_numbers(invalid: float) -> None:
    with pytest.raises(ValueError):
        canonical_json(invalid)

    with pytest.raises(ValueError):
        canonical_json({"valor": invalid})


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
def test_parse_json_strict_rejects_constants(literal: str) -> None:
    with pytest.raises(ValueError):
        parse_json_strict(literal)

    with pytest.raises(ValueError):
        parse_json_strict(f'{{"valor": {literal}}}')


def test_parse_json_strict_accepts_valid_json() -> None:
    assert parse_json_strict('{"a": 1, "b": null}') == {"a": 1, "b": None}
