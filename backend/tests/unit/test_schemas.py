"""Unit tests for schemas and legacy-compatible nullable serialization (US4)."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from schemas import (
    MAX_CODE_LENGTH,
    ExecuteRequest,
    ExecuteResponse,
    ProblemSubmitRequest,
    SubmitRequest,
    SubmitResponse,
    TestCaseInput,
    TestCaseResult,
)


def _execute_response(**overrides) -> dict:
    data = {
        "stdout": "5\n",
        "stderr": "",
        "exit_code": 0,
        "timed_out": False,
        "time_ms": 12,
        "memory_mb": 45.2,
    }
    data.update(overrides)
    return data


def _test_case_result(**overrides) -> dict:
    data = {
        "stdin": "2 3",
        "expected_output": "5",
        "actual_output": "5\n",
        "passed": True,
        "stderr": "",
        "timed_out": False,
    }
    data.update(overrides)
    return data


def _submit_response(**overrides) -> dict:
    data = {
        "all_passed": True,
        "passed_count": 1,
        "total_count": 1,
        "status": "completed",
        "time_ms": 12,
        "memory_mb": 45.2,
        "results": [_test_case_result()],
    }
    data.update(overrides)
    return data


def test_null_metrics_serialize_as_null_not_zero():
    execute = ExecuteResponse(**_execute_response(time_ms=None, memory_mb=None))
    execute_data = execute.model_dump()
    assert "time_ms" in execute_data
    assert "memory_mb" in execute_data
    assert execute_data["time_ms"] is None
    assert execute_data["memory_mb"] is None
    execute_json = json.loads(execute.model_dump_json())
    assert execute_json["time_ms"] is None
    assert execute_json["memory_mb"] is None

    submit = SubmitResponse(**_submit_response(time_ms=None, memory_mb=None))
    submit_data = submit.model_dump()
    assert "time_ms" in submit_data
    assert "memory_mb" in submit_data
    assert submit_data["time_ms"] is None
    assert submit_data["memory_mb"] is None
    submit_json = json.loads(submit.model_dump_json())
    assert submit_json["time_ms"] is None
    assert submit_json["memory_mb"] is None


@pytest.mark.parametrize(
    "schema_class,base_factory",
    [
        (ExecuteResponse, _execute_response),
        (SubmitResponse, _submit_response),
    ],
)
def test_metric_validation_bounds(schema_class, base_factory):
    assert schema_class(**base_factory(time_ms=0, memory_mb=0)).time_ms == 0
    assert schema_class(**base_factory(time_ms=5000, memory_mb=128)).memory_mb == 128

    with pytest.raises(ValidationError):
        schema_class(**base_factory(time_ms=-1))
    with pytest.raises(ValidationError):
        schema_class(**base_factory(memory_mb=-0.1))
    with pytest.raises(ValidationError):
        schema_class(**base_factory(memory_mb=128.1))


@pytest.mark.parametrize("status", ["completed", "timeout", "error"])
def test_status_allowed_values(status):
    response = SubmitResponse(**_submit_response(status=status))
    assert response.status == status


@pytest.mark.parametrize("status", ["running", "success", "", None])
def test_status_rejects_disallowed_values(status):
    with pytest.raises(ValidationError):
        SubmitResponse(**_submit_response(status=status))


def test_code_size_limit_is_64kb():
    max_code = "a" * MAX_CODE_LENGTH
    too_big = max_code + "a"

    assert ExecuteRequest(code=max_code).code == max_code
    with pytest.raises(ValidationError):
        ExecuteRequest(code=too_big)

    assert ProblemSubmitRequest(code=max_code).code == max_code
    with pytest.raises(ValidationError):
        ProblemSubmitRequest(code=too_big)

    assert SubmitRequest(
        code=max_code,
        test_cases=[{"expected_output": "ok"}],
    ).code == max_code
    with pytest.raises(ValidationError):
        SubmitRequest(
            code=too_big,
            test_cases=[{"expected_output": "ok"}],
        )


def test_client_supplied_metric_fields_are_ignored():
    execute = ExecuteRequest.model_validate(
        {"code": "print(1)", "time_ms": 9999, "memory_mb": 999}
    )
    assert execute.model_dump() == {"code": "print(1)", "stdin": ""}
    assert not hasattr(execute, "time_ms")
    assert not hasattr(execute, "memory_mb")

    problem = ProblemSubmitRequest.model_validate(
        {"code": "print(1)", "time_ms": -5, "memory_mb": 1000}
    )
    assert problem.model_dump() == {"code": "print(1)"}
    assert not hasattr(problem, "time_ms")
    assert not hasattr(problem, "memory_mb")

    case = TestCaseInput.model_validate(
        {
            "stdin": "1",
            "expected_output": "1",
            "time_ms": 777,
            "memory_mb": 888,
        }
    )
    assert case.model_dump() == {"stdin": "1", "expected_output": "1"}
    assert not hasattr(case, "time_ms")
    assert not hasattr(case, "memory_mb")

    submit = SubmitRequest.model_validate(
        {
            "code": "print(1)",
            "time_ms": 111,
            "memory_mb": 222,
            "test_cases": [
                {
                    "stdin": "1",
                    "expected_output": "1",
                    "time_ms": 333,
                    "memory_mb": 444,
                }
            ],
        }
    )
    data = submit.model_dump()
    assert set(data) == {"code", "test_cases"}
    assert data["test_cases"] == [{"stdin": "1", "expected_output": "1"}]


def test_response_schemas_match_contracts():
    assert set(ExecuteResponse.model_fields) == {
        "stdout",
        "stderr",
        "exit_code",
        "timed_out",
        "time_ms",
        "memory_mb",
    }
    assert set(SubmitResponse.model_fields) == {
        "all_passed",
        "passed_count",
        "total_count",
        "status",
        "time_ms",
        "memory_mb",
        "results",
    }
    assert set(TestCaseResult.model_fields) == {
        "stdin",
        "expected_output",
        "actual_output",
        "passed",
        "stderr",
        "timed_out",
    }
    assert set(ProblemSubmitRequest.model_fields) == {"code"}

    execute_payload = _execute_response()
    execute = ExecuteResponse.model_validate(execute_payload)
    assert execute.model_dump() == execute_payload

    submit_payload = _submit_response()
    submit = SubmitResponse.model_validate(submit_payload)
    assert submit.model_dump() == submit_payload

    timeout_payload = _execute_response(
        stdout="",
        stderr="Tempo limite de 5s excedido.",
        exit_code=137,
        timed_out=True,
        time_ms=5000,
        memory_mb=None,
    )
    assert ExecuteResponse.model_validate(timeout_payload).model_dump() == timeout_payload
