"""Testes unitários do bloco adaptado de Entrada e Saída (T026)."""

from __future__ import annotations

from pathlib import Path

from importer.canonical import CanonicalCase, ParsedExercise, parse_canonical_data
from importer.mapping import build_description, map_exercise

FIXTURES = Path(__file__).parent / "fixtures" / "exercism" / "exercises"

TITLE = "## Entrada e Saída (SandCode)"
HIDDEN_SENTINELS = ("HIDDEN-INPUT-SENTINEL", "HIDDEN-EXPECTED-SENTINEL")


def _parse(slug: str) -> ParsedExercise:
    raw = (FIXTURES / slug / "canonical-data.json").read_text(encoding="utf-8")
    return parse_canonical_data(slug, raw)


def test_block_title_python_instruction_and_canonical_output_rule() -> None:
    parsed = _parse("two-fer")
    description = build_description(parsed, map_exercise(parsed).cases, "")

    assert description.startswith(TITLE + "\n")
    assert "json.loads(sys.stdin.read())" in description
    assert (
        'json.dumps(resultado, sort_keys=True, separators=(",", ":"), ensure_ascii=False)'
        in description
    )
    assert "strings entre aspas duplas" in description
    assert "chaves fora de ordem alfabética" in description
    assert "Referências a funções, classes ou métodos" in description


def test_fields_are_sorted_union_of_first_level_input_keys() -> None:
    cases = [
        CanonicalCase("c1", "primeiro", {"z": 1, "a": {"nested": 2}}, "ok", "primeiro"),
        CanonicalCase("c2", "segundo", {"m": 3, "a": 4}, "ok", "segundo"),
    ]
    parsed = ParsedExercise("campos", cases, 0)
    description = build_description(parsed, map_exercise(parsed).cases, None)

    assert "`a`, `m`, `z`" in description
    assert "`nested`" not in description


def test_empty_input_fields_reports_empty_object() -> None:
    cases = [
        CanonicalCase("c1", "primeiro", {}, "1", "primeiro"),
        CanonicalCase("c2", "segundo", [], "2", "segundo"),
    ]
    parsed = ParsedExercise("sem-campos", cases, 0)
    description = build_description(parsed, map_exercise(parsed).cases, None)

    assert "`{}`" in description
    assert "objeto JSON vazio" in description


def test_example_uses_first_public_case_and_never_hidden_data() -> None:
    cases = [
        CanonicalCase("c1", "público 1", {"b": 2, "a": 1}, 1, "público 1"),
        CanonicalCase("c2", "público 2", {"a": 2}, 2, "público 2"),
        CanonicalCase("c3", "oculto 1", {"a": 3}, 3, "oculto 1"),
        CanonicalCase(
            "c4",
            "oculto 2",
            {"secret": HIDDEN_SENTINELS[0]},
            HIDDEN_SENTINELS[1],
            "oculto 2",
        ),
    ]
    parsed = ParsedExercise("isolamento", cases, 0)
    mapped = map_exercise(parsed)
    description = build_description(parsed, mapped.cases, None)

    assert [case.is_public for case in mapped.cases] == [True, True, False, False]
    assert "Entrada: {\"a\":1,\"b\":2}\nSaída: 1" in description
    for sentinel in HIDDEN_SENTINELS:
        assert sentinel not in description


def test_two_fer_example_is_public_and_excludes_hidden_sentinel() -> None:
    parsed = _parse("two-fer")
    description = build_description(parsed, map_exercise(parsed).cases, "")

    assert "Entrada: {\"name\":null}\nSaída: \"One for you, one for me.\"" in description
    assert "`name`" in description
    assert "One for Bob, one for me." not in description
    assert '{"name":"Bob"}' not in description


def test_verbatim_description_md_after_separator() -> None:
    parsed = _parse("two-fer")
    original = (FIXTURES / "two-fer" / "description.md").read_text(encoding="utf-8")
    description = build_description(parsed, map_exercise(parsed).cases, original)

    assert "\n\n---\n\n" in description
    assert description.endswith(original)
    assert "|Name    |String to return" in description
    assert "```text" in description


def test_without_description_md_returns_only_the_block() -> None:
    parsed = _parse("two-fer")
    description = build_description(parsed, map_exercise(parsed).cases, None)

    assert "---" not in description
    assert description.startswith(TITLE)
