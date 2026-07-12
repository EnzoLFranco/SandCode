"""
Popula o banco com alguns problemas iniciais pra praticar lógica.

Rodar:
    python seed.py
"""

from backend.database import create_db_and_tables, engine
from backend.models import Problem, TestCase
from sqlmodel import Session, select


def seed() -> None:
    create_db_and_tables()

    with Session(engine) as session:
        # Evita duplicar se o script rodar mais de uma vez
        existing = session.exec(select(Problem)).first()
        if existing:
            print("Banco já tem problemas cadastrados. Nada foi feito.")
            return

        problems_data = [
            {
                "slug": "soma-de-dois-numeros",
                "title": "Soma de dois números",
                "description": (
                    "Leia dois números inteiros, separados por espaço, "
                    "em uma única linha, e imprima a soma deles.\n\n"
                    "Exemplo de entrada: 2 3\n"
                    "Exemplo de saída: 5"
                ),
                "difficulty": "facil",
                "test_cases": [
                    {"stdin": "2 3", "expected_output": "5", "is_public": True},
                    {"stdin": "-1 1", "expected_output": "0", "is_public": True},
                    {"stdin": "100 200", "expected_output": "300", "is_public": False},
                    {"stdin": "-50 -50", "expected_output": "-100", "is_public": False},
                ],
            },
            {
                "slug": "palindromo",
                "title": "Palíndromo",
                "description": (
                    "Leia uma palavra e imprima 'sim' se ela for um "
                    "palíndromo (lida da mesma forma de trás pra frente), "
                    "ou 'nao' caso contrário.\n\n"
                    "Exemplo de entrada: arara\n"
                    "Exemplo de saída: sim"
                ),
                "difficulty": "facil",
                "test_cases": [
                    {"stdin": "arara", "expected_output": "sim", "is_public": True},
                    {"stdin": "python", "expected_output": "nao", "is_public": True},
                    {"stdin": "ovo", "expected_output": "sim", "is_public": False},
                    {"stdin": "reflorestamento", "expected_output": "nao", "is_public": False},
                ],
            },
            {
                "slug": "fibonacci",
                "title": "N-ésimo termo de Fibonacci",
                "description": (
                    "Leia um número inteiro N e imprima o N-ésimo termo da "
                    "sequência de Fibonacci, considerando que o termo 0 é 0 "
                    "e o termo 1 é 1.\n\n"
                    "Exemplo de entrada: 6\n"
                    "Exemplo de saída: 8"
                ),
                "difficulty": "medio",
                "test_cases": [
                    {"stdin": "0", "expected_output": "0", "is_public": True},
                    {"stdin": "6", "expected_output": "8", "is_public": True},
                    {"stdin": "10", "expected_output": "55", "is_public": False},
                    {"stdin": "1", "expected_output": "1", "is_public": False},
                ],
            },
        ]

        for data in problems_data:
            test_cases_data = data.pop("test_cases")
            problem = Problem(**data)
            session.add(problem)
            session.commit()
            session.refresh(problem)

            for tc in test_cases_data:
                session.add(TestCase(problem_id=problem.id, **tc))
            session.commit()

        print(f"{len(problems_data)} problemas cadastrados com sucesso.")


if __name__ == "__main__":
    seed()
