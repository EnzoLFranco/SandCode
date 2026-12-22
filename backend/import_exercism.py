"""Wrapper fino da CLI de importação de exercícios do Exercism."""

from __future__ import annotations

from importer.cli import main as cli_main


def main() -> SystemExit:
    """Chama `importer.cli.main()` e retorna `SystemExit` com o código de saída."""
    return SystemExit(cli_main())


if __name__ == "__main__":
    raise main()
