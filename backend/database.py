"""Configuração da conexão com o banco SQLite."""

from __future__ import annotations

import os

from sqlmodel import Session, SQLModel, create_engine

# Em Docker (docker-compose.yml) o banco precisa ficar no named volume
# /app/data: bind mounts via virtiofs quebram o SQLite (o inode do arquivo
# muda após a primeira transação -> SQLITE_READONLY_DBMOVED).
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./plataforma.db")

# check_same_thread=False é necessário porque o FastAPI pode acessar
# a mesma conexão a partir de threads diferentes.
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

# Colunas adicionadas pela feature de métricas de execução. Todas são
# anuláveis para manter compatibilidade com registros legados.
_SUBMISSION_MIGRATION_COLUMNS: dict[str, str] = {
    "time_ms": "INTEGER",
    "memory_mb": "FLOAT",
    "status": "TEXT",
}


def _migrate_submission_columns() -> None:
    """Adiciona colunas de métricas ausentes em bancos legados (idempotente)."""
    with engine.begin() as connection:
        existing_columns = {
            row[1]
            for row in connection.exec_driver_sql("PRAGMA table_info(submission)")
        }
        if not existing_columns:
            # A tabela ainda não existe (será criada por create_all já com as
            # colunas); não há nada para migrar.
            return
        for column_name, column_type in _SUBMISSION_MIGRATION_COLUMNS.items():
            if column_name not in existing_columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE submission ADD COLUMN {column_name} {column_type}"
                )


def create_db_and_tables() -> None:
    SQLModel.metadata.create_all(engine)
    _migrate_submission_columns()


def get_session():
    with Session(engine) as session:
        yield session
