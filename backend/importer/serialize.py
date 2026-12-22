"""Serialização canônica em JSON de uma linha (stdlib)."""

from __future__ import annotations

import json
from typing import Any


def _reject_constant(value: str) -> Any:
    raise ValueError(f"Constante JSON não permitida: {value}")


def parse_json_strict(raw: str) -> Any:
    """Faz parse de JSON rejeitando as constantes NaN/Infinity/-Infinity."""
    return json.loads(raw, parse_constant=_reject_constant)


def canonical_json(value: Any) -> str:
    """Serializa `value` em JSON canônico de uma linha, sem quebra final."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
