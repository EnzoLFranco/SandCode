"""Fontes local e remota de exercícios do Exercism."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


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
