"""Schemas Pydantic de request/response da API (Princípio V).

Os limites e formatos seguem `specs/001-metricas-execucao/contracts/` e
`data-model.md`. Campos extras enviados pelo cliente (incluindo `time_ms` e
`memory_mb`) são ignorados: as métricas são sempre calculadas pelo servidor.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_CODE_LENGTH = 64 * 1024  # 64 KB

SubmissionStatus = Literal["completed", "timeout", "error"]


class ExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = Field(max_length=MAX_CODE_LENGTH)
    stdin: str = ""


class ExecuteResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool
    time_ms: int | None = Field(default=None, ge=0)
    memory_mb: float | None = Field(default=None, ge=0, le=128)


class TestCaseInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    stdin: str = ""
    expected_output: str


class SubmitRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = Field(max_length=MAX_CODE_LENGTH)
    test_cases: list[TestCaseInput]


class TestCaseResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    stdin: str
    expected_output: str
    actual_output: str
    passed: bool
    stderr: str
    timed_out: bool


class SubmitResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    all_passed: bool
    passed_count: int
    total_count: int
    status: SubmissionStatus
    time_ms: int | None = Field(default=None, ge=0)
    memory_mb: float | None = Field(default=None, ge=0, le=128)
    results: list[TestCaseResult]


class ProblemSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int
    slug: str
    title: str
    difficulty: str


class ProblemExample(BaseModel):
    model_config = ConfigDict(extra="ignore")

    stdin: str
    expected_output: str


class ProblemDetail(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int
    slug: str
    title: str
    description: str
    difficulty: str
    examples: list[ProblemExample]


class ProblemSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = Field(max_length=MAX_CODE_LENGTH)
