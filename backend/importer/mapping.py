"""Mapeamento de exercícios parseados para Problem/TestCase."""

from __future__ import annotations

from dataclasses import dataclass

from importer.canonical import ParsedExercise
from importer.serialize import canonical_json


@dataclass(frozen=True)
class MappedCase:
    source_uuid: str
    stdin: str
    expected_output: str
    is_public: bool
    context_description: str


@dataclass(frozen=True)
class MappedExercise:
    slug: str
    title: str
    difficulty: str
    description: str
    cases: list[MappedCase]


def humanize_slug(slug: str) -> str:
    """Converte slug em título humanizado (ex.: `two-fer` -> `Two Fer`)."""
    return slug.replace("-", " ").title()


def public_count(total: int) -> int:
    """Quantidade de casos públicos para T folhas; 0 sinaliza skip (T < 2)."""
    if total < 2:
        return 0
    return min(3, max(1, (total + 1) // 2))


def build_description(
    parsed: ParsedExercise,
    cases: list[MappedCase],
    description_md: str | None = None,
) -> str:
    """Gera o bloco de I/O seguido do `description.md` verbatim, quando existir."""
    fields = sorted(
        {
            key
            for case in parsed.cases
            if isinstance(case.input, dict)
            for key in case.input
        }
    )
    if fields:
        entry_line = (
            "- Entrada: leia uma única linha do stdin contendo um objeto JSON com os "
            "campos: "
            + ", ".join(f"`{key}`" for key in fields)
            + "."
        )
    else:
        entry_line = (
            "- Entrada: leia uma única linha do stdin contendo o objeto JSON vazio `{}`."
        )

    block = (
        "## Entrada e Saída (SandCode)\n\n"
        "Este exercício foi importado do Exercism e é resolvido no modo stdin/stdout "
        "(script que lê de stdin e escreve em stdout).\n\n"
        f"{entry_line}\n"
        "- Saída: imprima uma única linha no stdout contendo apenas o valor JSON do "
        "resultado: strings entre aspas duplas, booleanos `true`/`false`, `null` literal, "
        "números ou estruturas JSON. Não imprima texto extra, espaços internos nem "
        "chaves fora de ordem alfabética.\n"
        "- Em Python: leia com `json.loads(sys.stdin.read())` e imprima com "
        '`json.dumps(resultado, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.\n'
    )
    first_public = next((case for case in cases if case.is_public), None)
    if first_public is not None:
        block += (
            "\nExemplo:\n"
            f"Entrada: {first_public.stdin}\n"
            f"Saída: {first_public.expected_output}\n"
        )
    block += (
        "\nO texto original do Exercism está abaixo. Referências a funções, classes ou "
        "métodos descrevem o problema original e não a interface deste ambiente.\n"
    )

    if description_md:
        return f"{block}\n---\n\n{description_md}"
    return block


def map_exercise(parsed: ParsedExercise, description_md: str = "") -> MappedExercise:
    """Mapeia um exercício parseado para a representação pronta para persistência."""
    public = public_count(len(parsed.cases))
    cases = [
        MappedCase(
            source_uuid=case.uuid,
            stdin=canonical_json(case.input),
            expected_output=canonical_json(case.expected),
            is_public=index < public,
            context_description=case.context_description,
        )
        for index, case in enumerate(parsed.cases)
    ]
    return MappedExercise(
        slug=parsed.slug,
        title=humanize_slug(parsed.slug),
        difficulty="medio",
        description=build_description(parsed, cases, description_md or None),
        cases=cases,
    )
