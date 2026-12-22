"""
Modelos de dados (tabelas do banco) da plataforma.

Problem       -> um exercício (enunciado, dificuldade)
TestCase      -> um caso de teste de um problema (entrada + saída esperada)
Submission    -> um histórico de tentativa de resolução de um problema
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


class Problem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    slug: str = Field(unique=True, index=True)  # ex: "soma-de-dois-numeros"
    title: str
    description: str
    difficulty: str  # "facil" | "medio" | "dificil"
    # Origem interna: "exercism" para importados, NULL para manuais/seed/legados.
    source: str | None = Field(default=None)

    test_cases: list["TestCase"] = Relationship(back_populates="problem")
    submissions: list["Submission"] = Relationship(back_populates="problem")


class TestCase(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint(
            "problem_id",
            "source_uuid",
            name="uq_testcase_problem_source_uuid",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    problem_id: int = Field(foreign_key="problem.id")
    stdin: str = ""
    expected_output: str
    # Casos "públicos" aparecem no enunciado como exemplo pro usuário.
    # Casos "ocultos" só são usados na validação, pra evitar que a
    # pessoa apenas hardcode a resposta de um exemplo específico.
    is_public: bool = False
    # Campos internos da importação (NULL para casos manuais/seed).
    source_uuid: str | None = Field(default=None)
    context_description: str | None = Field(default=None)

    problem: Optional[Problem] = Relationship(back_populates="test_cases")


class Submission(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    problem_id: int = Field(foreign_key="problem.id")
    code: str
    passed_count: int
    total_count: int
    all_passed: bool
    created_at: datetime = Field(default_factory=datetime.utcnow)
    # Métricas de execução (novas; nulas para registros legados e falhas sem
    # envelope). Ver data-model.md (Submission.time_ms, memory_mb, status).
    time_ms: int | None = Field(default=None)
    memory_mb: float | None = Field(default=None)
    status: str | None = Field(default=None)

    problem: Optional[Problem] = Relationship(back_populates="submissions")