from sandbox import runner


def test_docker_command_uses_shared_volume_for_script(monkeypatch) -> None:
    monkeypatch.setattr(runner, "SANDBOX_SHARED_VOLUME", "sandcode-sandbox-workspace")

    command = runner._build_docker_command(
        "/sandbox-workspace/tmpabc/solucao.py"
    )

    assert "sandcode-sandbox-workspace:/sandbox-workspace:ro" in command
    assert (
        "/sandbox-workspace/tmpabc/solucao.py:/sandbox/solucao.py:ro"
        not in command
    )


def test_docker_command_mounts_local_script_without_shared_volume(monkeypatch) -> None:
    monkeypatch.setattr(runner, "SANDBOX_SHARED_VOLUME", None)
    script_path = "/tmp/tmpabc/solucao.py"

    command = runner._build_docker_command(script_path)

    assert f"{script_path}:/sandbox/solucao.py:ro" in command
