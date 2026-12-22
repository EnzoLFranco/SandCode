"""Parse, validação e achatamento de canonical-data.json."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from importer.serialize import parse_json_strict

INVALID_STRUCTURE = "canonical-data.json inválido"
DUPLICATE_UUID = "uuid duplicado"


class CanonicalDataError(Exception):
    """Dados canônicos inválidos; invalida o exercício inteiro sem escrita."""


@dataclass(frozen=True)
class CanonicalCase:
    uuid: str
    description: str
    input: Any
    expected: Any
    context_description: str


@dataclass(frozen=True)
class ParsedExercise:
    slug: str
    cases: list[CanonicalCase]
    excluded_expected_errors: int


def _is_expected_error(expected: Any) -> bool:
    return isinstance(expected, dict) and set(expected.keys()) == {"error"}


def parse_canonical_data(slug: str, raw: str) -> ParsedExercise:
    """Valida e achata `canonical-data.json` em ordem DFS, filtrando erros esperados."""
    try:
        document = parse_json_strict(raw)
    except (ValueError, TypeError):
        raise CanonicalDataError(INVALID_STRUCTURE) from None

    if not isinstance(document, dict) or not isinstance(document.get("cases"), list):
        raise CanonicalDataError(INVALID_STRUCTURE)

    cases: list[CanonicalCase] = []
    seen_uuids: set[str] = set()
    excluded_expected_errors = 0

    def _walk(nodes: list[Any], context: list[str]) -> None:
        nonlocal excluded_expected_errors
        for node in nodes:
            if not isinstance(node, dict):
                raise CanonicalDataError(INVALID_STRUCTURE)
            if "cases" in node:
                if not isinstance(node["cases"], list):
                    raise CanonicalDataError(INVALID_STRUCTURE)
                group_description = node.get("description")
                if group_description is not None and not isinstance(
                    group_description, str
                ):
                    raise CanonicalDataError(INVALID_STRUCTURE)
                next_context = context + ([group_description] if group_description else [])
                _walk(node["cases"], next_context)
                continue

            uuid = node.get("uuid")
            description = node.get("description")
            if (
                not isinstance(uuid, str)
                or not uuid
                or not isinstance(description, str)
                or "input" not in node
                or "expected" not in node
            ):
                raise CanonicalDataError(INVALID_STRUCTURE)
            if uuid in seen_uuids:
                raise CanonicalDataError(DUPLICATE_UUID)
            seen_uuids.add(uuid)

            if _is_expected_error(node["expected"]):
                excluded_expected_errors += 1
                continue

            cases.append(
                CanonicalCase(
                    uuid=uuid,
                    description=description,
                    input=node["input"],
                    expected=node["expected"],
                    context_description=" > ".join([*context, description]),
                )
            )

    _walk(document["cases"], [])
    return ParsedExercise(
        slug=slug,
        cases=cases,
        excluded_expected_errors=excluded_expected_errors,
    )
