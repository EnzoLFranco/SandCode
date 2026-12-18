"""Wiring da aplicação FastAPI da plataforma de exercícios.

Rotas em `routes.py`; execução isolada e chamadas a `subprocess` em
`sandbox/runner.py`; schemas Pydantic em `schemas.py`.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from database import create_db_and_tables
from routes import router
from sandbox.runner import SandboxUnavailableError

app = FastAPI(title="Plataforma de Exercícios - API")

# Libera acesso apenas ao frontend local (origin do Vite).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(SandboxUnavailableError)
async def sandbox_unavailable_handler(
    request: Request, exc: SandboxUnavailableError
) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "Sandbox indisponível"},
    )


@app.on_event("startup")
def on_startup() -> None:
    # Cria as tabelas/migra colunas se ainda não existirem (não substitui o
    # seed.py, que popula os dados iniciais).
    create_db_and_tables()


app.include_router(router)
