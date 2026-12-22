"""Fontes local e remota de exercícios do Exercism (apenas stdlib)."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GITHUB_API_TREE_URL = (
    "https://api.github.com/repos/exercism/problem-specifications/"
    "git/trees/main?recursive=1"
)
RAW_BASE_URL = (
    "https://raw.githubusercontent.com/exercism/problem-specifications/"
    "main/exercises"
)
USER_AGENT = "SandCode-Importer/1.0"
HTTP_TIMEOUT_SECONDS = 15

_CANONICAL_PATH = re.compile(r"exercises/([^/]+)/canonical-data\.json")


@dataclass(frozen=True)
class ExerciseFiles:
    canonical_data: str
    description: str | None


class SourceError(Exception):
    """Erro de acesso à fonte de exercícios."""


class ExerciseNotFoundError(SourceError):
    """Exercício ou canonical-data.json ausente na fonte."""


class SourceUnavailableError(SourceError):
    """Fonte inacessível ou indisponível."""


def _http_get(url: str) -> bytes | None:
    """Baixa `url`; devolve None em 404 e lança SourceUnavailableError nos demais erros."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(
            request, timeout=HTTP_TIMEOUT_SECONDS
        ) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise SourceUnavailableError("falha de rede") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise SourceUnavailableError("falha de rede") from None


class LocalSource:
    """Lê `<source-dir>/exercises/<slug>/canonical-data.json` e `description.md`."""

    def __init__(self, source_dir: str | Path) -> None:
        self.source_dir = Path(source_dir)

    def list_exercises(self) -> list[str]:
        exercises_dir = self.source_dir / "exercises"
        if not self.source_dir.is_dir() or not exercises_dir.is_dir():
            raise SourceUnavailableError("fonte local indisponível")
        return sorted(
            entry.name for entry in exercises_dir.iterdir() if entry.is_dir()
        )

    def read_exercise(self, slug: str) -> ExerciseFiles:
        if not self.source_dir.is_dir():
            raise SourceUnavailableError("fonte local indisponível")
        exercise_dir = self.source_dir / "exercises" / slug
        canonical_path = exercise_dir / "canonical-data.json"
        if not exercise_dir.is_dir() or not canonical_path.is_file():
            raise ExerciseNotFoundError("sem canonical-data.json")
        try:
            canonical_data = canonical_path.read_text(encoding="utf-8")
            description_path = exercise_dir / "description.md"
            description = (
                description_path.read_text(encoding="utf-8")
                if description_path.is_file()
                else None
            )
        except (OSError, UnicodeError):
            raise SourceUnavailableError("falha ao ler fonte local") from None
        return ExerciseFiles(canonical_data=canonical_data, description=description)


class RemoteSource:
    """Lê exercícios do repositório público oficial via `urllib.request`."""

    def list_exercises(self) -> list[str]:
        body = _http_get(GITHUB_API_TREE_URL)
        if body is None:
            raise SourceUnavailableError("falha de rede")
        try:
            payload: Any = json.loads(body.decode("utf-8"))
            entries = payload["tree"]
        except (ValueError, KeyError, TypeError, UnicodeError):
            raise SourceUnavailableError("falha de rede") from None
        if not isinstance(entries, list):
            raise SourceUnavailableError("falha de rede")
        slugs: set[str] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            path = entry.get("path")
            if isinstance(path, str):
                match = _CANONICAL_PATH.fullmatch(path)
                if match is not None:
                    slugs.add(match.group(1))
        return sorted(slugs)

    def read_exercise(self, slug: str) -> ExerciseFiles:
        base = f"{RAW_BASE_URL}/{slug}"
        canonical = _http_get(f"{base}/canonical-data.json")
        if canonical is None:
            raise ExerciseNotFoundError("sem canonical-data.json")
        description = _http_get(f"{base}/description.md")
        try:
            return ExerciseFiles(
                canonical_data=canonical.decode("utf-8"),
                description=(
                    None if description is None else description.decode("utf-8")
                ),
            )
        except UnicodeError:
            raise SourceUnavailableError("falha de rede") from None
