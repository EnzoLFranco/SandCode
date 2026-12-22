"""Testes de fontes local e remota (T031) — sem rede real."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from importer import fetch
from importer.fetch import (
    ExerciseNotFoundError,
    LocalSource,
    RemoteSource,
    SourceUnavailableError,
)

FIXTURES = Path(__file__).parent / "fixtures" / "exercism"
EXERCISES = FIXTURES / "exercises"
RAW_BASE = "https://raw.githubusercontent.com/exercism/problem-specifications/main/exercises"
TREE_URL = (
    "https://api.github.com/repos/exercism/problem-specifications/"
    "git/trees/main?recursive=1"
)


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args) -> bool:
        return False


def _fake_urlopen_factory(
    monkeypatch: pytest.MonkeyPatch,
    handler: Any,
) -> list[tuple[str, str | None, int | None]]:
    calls: list[tuple[str, str | None, int | None]] = []

    def fake_urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        user_agent = (
            req.get_header("User-agent") if hasattr(req, "get_header") else None
        )
        calls.append((url, user_agent, timeout))
        result = handler(url)
        if isinstance(result, BaseException):
            raise result
        return _FakeResponse(result)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return calls


def test_local_source_lists_sorted_and_reads_canonical_and_description() -> None:
    source = LocalSource(FIXTURES)

    slugs = source.list_exercises()
    assert slugs == sorted(slugs)
    assert len(slugs) == 12
    assert "leap" in slugs
    assert "two-fer" in slugs

    files = source.read_exercise("leap")
    assert json.loads(files.canonical_data)["exercise"] == "leap"
    assert files.description == (EXERCISES / "leap" / "description.md").read_text(
        encoding="utf-8"
    )


def test_local_source_handles_missing_description_and_missing_canonical() -> None:
    source = LocalSource(FIXTURES)

    without_description = source.read_exercise("missing-description")
    assert without_description.description is None
    assert json.loads(without_description.canonical_data)["exercise"] == (
        "missing-description"
    )

    with pytest.raises(ExerciseNotFoundError):
        source.read_exercise("no-canonical-data")

    with pytest.raises(ExerciseNotFoundError):
        source.read_exercise("slug-inexistente")


@pytest.mark.parametrize(
    "missing", ["nao-existe", EXERCISES / "leap" / "canonical-data.json"]
)
def test_local_source_invalid_source_dir(missing) -> None:
    with pytest.raises(SourceUnavailableError):
        LocalSource(missing).list_exercises()
    with pytest.raises(SourceUnavailableError):
        LocalSource(missing).read_exercise("leap")


def test_remote_read_exercise_uses_raw_urls_user_agent_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    canonical = (EXERCISES / "leap" / "canonical-data.json").read_bytes()
    description = (EXERCISES / "leap" / "description.md").read_bytes()

    def handler(url: str) -> bytes:
        if url.endswith("/canonical-data.json"):
            return canonical
        return description

    calls = _fake_urlopen_factory(monkeypatch, handler)
    files = RemoteSource().read_exercise("leap")

    assert files.canonical_data == canonical.decode("utf-8")
    assert files.description == description.decode("utf-8")
    assert [url for url, _, _ in calls] == [
        f"{RAW_BASE}/leap/canonical-data.json",
        f"{RAW_BASE}/leap/description.md",
    ]
    assert all(agent for _, agent, _ in calls)
    assert all(timeout == fetch.HTTP_TIMEOUT_SECONDS == 15 for _, _, timeout in calls)


def test_remote_description_404_is_none_and_canonical_404_is_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    canonical = (EXERCISES / "leap" / "canonical-data.json").read_bytes()

    def handler(url: str):
        if url.endswith("/description.md"):
            return urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return canonical

    _fake_urlopen_factory(monkeypatch, handler)
    files = RemoteSource().read_exercise("leap")
    assert files.description is None

    def canonical_404(url: str):
        return urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    _fake_urlopen_factory(monkeypatch, canonical_404)
    with pytest.raises(ExerciseNotFoundError):
        RemoteSource().read_exercise("ausente")


def test_remote_list_exercises_uses_tree_api_and_returns_sorted_slugs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = {
        "tree": [
            {"path": "exercises/two-fer/canonical-data.json"},
            {"path": "exercises/leap/canonical-data.json"},
            {"path": "exercises/leap/description.md"},
            {"path": "exercises/sem-canonical/description.md"},
            {"path": "README.md"},
        ]
    }

    calls = _fake_urlopen_factory(monkeypatch, lambda _url: json.dumps(tree).encode())
    slugs = RemoteSource().list_exercises()

    assert slugs == ["leap", "two-fer"]
    assert [url for url, _, _ in calls] == [TREE_URL]
    assert calls[0][1]
    assert calls[0][2] == 15


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.URLError("C:\\host\\interno\\segredo"),
        socket.timeout("timed out"),
        urllib.error.HTTPError(TREE_URL, 500, "Server Error", {}, None),
    ],
)
def test_remote_errors_map_to_source_unavailable_without_host_paths(
    monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    _fake_urlopen_factory(monkeypatch, lambda _url: error)

    with pytest.raises(SourceUnavailableError) as exc_info:
        RemoteSource().list_exercises()
    assert "C:\\" not in str(exc_info.value)
    assert "segredo" not in str(exc_info.value)

    with pytest.raises(SourceUnavailableError) as exc_info:
        RemoteSource().read_exercise("leap")
    assert "C:\\" not in str(exc_info.value)
    assert "segredo" not in str(exc_info.value)
