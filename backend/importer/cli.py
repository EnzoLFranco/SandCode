"""Interface de linha de comando do importador."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from sqlalchemy.exc import OperationalError, SQLAlchemyError

import database
from importer.canonical import CanonicalDataError, parse_canonical_data
from importer.fetch import (
    ExerciseNotFoundError,
    LocalSource,
    RemoteSource,
    SourceUnavailableError,
)
from importer.mapping import map_exercise, public_count
from importer.persist import PersistOutcome, is_lock_error, persist_exercise

logger = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="import_exercism.py",
        description="Importa exercícios do Exercism para o banco do SandCode.",
    )
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument(
        "--exercise",
        action="append",
        metavar="SLUG",
        help="Slug do exercício a importar (repetível).",
    )
    selection.add_argument(
        "--all",
        action="store_true",
        help="Importa todos os exercícios disponíveis na fonte.",
    )
    parser.add_argument(
        "--source-dir",
        metavar="PATH",
        help="Clone local de exercism/problem-specifications (sem rede).",
    )
    return parser


def _configure_logging() -> None:
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(levelname)s %(message)s",
            stream=sys.stderr,
        )


def _log_outcome(slug: str, outcome: PersistOutcome, excluded: int) -> None:
    counters = (
        f"casos_criados={outcome.created} "
        f"casos_atualizados={outcome.updated} "
        f"casos_removidos={outcome.removed} "
        f"erros_esperados_excluidos={excluded}"
    )
    if outcome.result in ("imported", "updated"):
        logger.info(
            "exercício processado: slug=%s resultado=%s %s",
            slug,
            outcome.result,
            counters,
        )
    elif outcome.result == "skipped":
        logger.warning(
            "exercício ignorado: slug=%s resultado=skipped motivo=%s %s",
            slug,
            outcome.reason,
            counters,
        )
    else:
        logger.error(
            "exercício falhou: slug=%s resultado=failed motivo=%s %s",
            slug,
            outcome.reason,
            counters,
        )


def _log_summary(totals: dict[str, int]) -> None:
    logger.info(
        "importação concluída: exercicios=%(exercicios)d "
        "importados=%(importados)d atualizados=%(atualizados)d "
        "ignorados=%(ignorados)d falhas=%(falhas)d "
        "casos_criados=%(casos_criados)d "
        "casos_atualizados=%(casos_atualizados)d "
        "casos_removidos=%(casos_removidos)d "
        "erros_esperados_excluidos=%(erros_esperados_excluidos)d",
        totals,
    )


def _empty_totals() -> dict[str, int]:
    return {
        "exercicios": 0,
        "importados": 0,
        "atualizados": 0,
        "ignorados": 0,
        "falhas": 0,
        "casos_criados": 0,
        "casos_atualizados": 0,
        "casos_removidos": 0,
        "erros_esperados_excluidos": 0,
    }


def main(argv: list[str] | None = None) -> int:
    """Executa a importação de exercícios e retorna o código de saída."""
    args = _build_parser().parse_args(argv)
    _configure_logging()
    totals = _empty_totals()

    if args.source_dir is None:
        source = RemoteSource()
    else:
        source_dir = Path(args.source_dir)
        if not source_dir.is_dir():
            logger.error("configuração inválida: motivo=source-dir inexistente")
            _log_summary(totals)
            return 1
        source = LocalSource(source_dir)

    try:
        slugs = (
            source.list_exercises()
            if args.all
            else list(dict.fromkeys(args.exercise or []))
        )
    except SourceUnavailableError:
        motive = (
            "source-dir inexistente"
            if isinstance(source, LocalSource)
            else "falha de rede"
        )
        logger.error("configuração inválida: motivo=%s", motive)
        _log_summary(totals)
        return 1

    try:
        database.create_db_and_tables()
    except SQLAlchemyError:
        logger.error("configuração inválida: motivo=banco indisponível")
        _log_summary(totals)
        return 1

    for slug in slugs:
        totals["exercicios"] += 1
        excluded = 0
        try:
            files = source.read_exercise(slug)
            if files.description is None:
                logger.warning("description.md ausente: slug=%s", slug)
            parsed = parse_canonical_data(slug, files.canonical_data)
            excluded = parsed.excluded_expected_errors
            if public_count(len(parsed.cases)) == 0:
                outcome = PersistOutcome(
                    "skipped", 0, 0, 0, "menos de 2 casos importáveis"
                )
            else:
                outcome = persist_exercise(
                    map_exercise(parsed, files.description or "")
                )
        except ExerciseNotFoundError:
            outcome = PersistOutcome(
                "skipped" if args.all else "failed",
                0,
                0,
                0,
                "sem canonical-data.json",
            )
        except SourceUnavailableError:
            outcome = PersistOutcome("failed", 0, 0, 0, "falha de rede")
        except CanonicalDataError as exc:
            outcome = PersistOutcome("failed", 0, 0, 0, str(exc))
        except OperationalError as exc:
            motive = (
                "banco indisponível após retentativas"
                if is_lock_error(exc)
                else "banco indisponível"
            )
            outcome = PersistOutcome("failed", 0, 0, 0, motive)
        except SQLAlchemyError:
            outcome = PersistOutcome("failed", 0, 0, 0, "banco indisponível")

        _log_outcome(slug, outcome, excluded)
        totals["erros_esperados_excluidos"] += excluded
        totals["casos_criados"] += outcome.created
        totals["casos_atualizados"] += outcome.updated
        totals["casos_removidos"] += outcome.removed
        if outcome.result == "imported":
            totals["importados"] += 1
        elif outcome.result == "updated":
            totals["atualizados"] += 1
        elif outcome.result == "skipped":
            totals["ignorados"] += 1
        else:
            totals["falhas"] += 1

    _log_summary(totals)
    return 1 if totals["falhas"] else 0
