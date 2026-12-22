"""Configuração da conexão com o banco SQLite."""

from __future__ import annotations

import logging
import os
import weakref

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

logger = logging.getLogger(__name__)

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

# Colunas adicionadas pela feature de importação do Exercism (data-model.md).
# Todas anuláveis para preservar registros manuais/seed sem reescrita.
_IMPORTER_MIGRATION_COLUMNS: dict[str, dict[str, str]] = {
    "problem": {"source": "TEXT"},
    "testcase": {"source_uuid": "TEXT", "context_description": "TEXT"},
}


_BUSY_TIMEOUT_LISTENERS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def configure_sqlite_engine(engine, busy_timeout_ms: int = 5000) -> None:
    """Aplica `PRAGMA busy_timeout` em toda conexão SQLite nova (idempotente)."""
    if engine.dialect.name != "sqlite":
        return
    timeout_ms = int(busy_timeout_ms)
    if timeout_ms < 0:
        raise ValueError("busy_timeout_ms deve ser não negativo")

    previous = _BUSY_TIMEOUT_LISTENERS.get(engine)
    if previous is not None:
        event.remove(engine, "connect", previous)

    def _on_connect(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(f"PRAGMA busy_timeout={timeout_ms}")
        finally:
            cursor.close()

    event.listen(engine, "connect", _on_connect)
    _BUSY_TIMEOUT_LISTENERS[engine] = _on_connect


configure_sqlite_engine(engine)


def _table_columns(engine, table_name: str) -> set[str]:
    with engine.connect() as connection:
        return {
            row[1]
            for row in connection.exec_driver_sql(f"PRAGMA table_info({table_name})")
        }


def _migrate_submission_columns(engine=None) -> None:
    """Adiciona colunas de métricas ausentes em bancos legados (idempotente)."""
    target = globals()["engine"] if engine is None else engine
    existing_columns = _table_columns(target, "submission")
    if not existing_columns:
        # A tabela ainda não existe (será criada por create_all já com as
        # colunas); não há nada para migrar.
        return
    with target.begin() as connection:
        for column_name, column_type in _SUBMISSION_MIGRATION_COLUMNS.items():
            if column_name not in existing_columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE submission ADD COLUMN {column_name} {column_type}"
                )


def _migrate_importer_schema(engine) -> None:
    """Adiciona colunas/índice do importador sem operações destrutivas."""
    for table_name, columns in _IMPORTER_MIGRATION_COLUMNS.items():
        existing_columns = _table_columns(engine, table_name)
        if not existing_columns:
            # Tabela criada por create_all já com as colunas e a constraint.
            continue
        with engine.begin() as connection:
            for column_name, column_type in columns.items():
                if column_name not in existing_columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"
                    )
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_testcase_problem_source_uuid "
            "ON testcase(problem_id, source_uuid)"
        )


def _configure_wal(engine) -> None:
    """Configura WAL de forma idempotente, com warning se indisponível."""
    if engine.dialect.name != "sqlite":
        return
    with engine.connect().execution_options(
        isolation_level="AUTOCOMMIT"
    ) as connection:
        mode = connection.exec_driver_sql("PRAGMA journal_mode=WAL").scalar()
    if str(mode).lower() != "wal":
        logger.warning("WAL indisponível; modo de journal mantido: %s", mode)


def create_db_and_tables() -> None:
    if engine not in _BUSY_TIMEOUT_LISTENERS:
        configure_sqlite_engine(engine)
    SQLModel.metadata.create_all(engine)
    _migrate_submission_columns(engine)
    _migrate_importer_schema(engine)
    _configure_wal(engine)


def get_session():
    with Session(engine) as session:
        yield session
