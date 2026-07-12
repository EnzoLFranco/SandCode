"""Configuração da conexão com o banco SQLite."""

from sqlmodel import Session, SQLModel, create_engine

DATABASE_URL = "sqlite:///./plataforma.db"

# check_same_thread=False é necessário porque o FastAPI pode acessar
# a mesma conexão a partir de threads diferentes.
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


def create_db_and_tables() -> None:
    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as session:
        yield session
