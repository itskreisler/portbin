from __future__ import annotations

import os
import stat
import sys

import pytest

from portbin import installer, platform


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(installer, "VERBOSE", False)


def _shim_step(name: str = "demo", command: str | None = None) -> dict:
    return {"type": "shim", "name": name, "command": command or str(platform.default_bin_dir() / "demo")}


def test_shim_on_posix_is_an_executable_shell_wrapper():
    installer._shim(_shim_step(), {})

    shim = platform.default_bin_dir() / "demo"
    content = shim.read_text()
    assert content.startswith("#!/bin/sh\n")
    assert 'exec ' in content and '"$@"' in content
    assert shim.stat().st_mode & stat.S_IXUSR
    assert not (platform.default_bin_dir() / "demo.cmd").exists()


def test_shim_runs_the_target_with_its_arguments(tmp_path):
    target = tmp_path / "real-demo"
    target.write_text('#!/bin/sh\necho "args:$@"\n')
    target.chmod(0o755)
    installer._shim(_shim_step(command=str(target)), {})

    shim = platform.default_bin_dir() / "demo"
    result = os.popen(f'{shim} --flag value').read()

    assert result.strip() == "args:--flag value"


def test_shim_on_windows_is_a_cmd_wrapper(monkeypatch):
    monkeypatch.setattr(platform, "is_windows", lambda: True)

    installer._shim(_shim_step(command=r"C:\Tools\demo.exe"), {})

    shim = platform.default_bin_dir() / "demo.cmd"
    # read bytes: Path.read_text() would translate CRLF to LF
    content = shim.read_bytes()
    assert content.startswith(b"@echo off\r\n")
    assert content.rstrip().endswith(b"%*")


def test_shim_honours_an_explicit_bin_dir(tmp_path):
    step = {**_shim_step(), "bin": str(tmp_path / "bin")}

    installer._shim(step, {})

    assert (tmp_path / "bin" / "demo").exists()


def test_run_executes_every_step_and_returns_true(demo_manifest):
    manifest, _ = demo_manifest

    assert installer.run(manifest, confirm=False) is True
    assert (platform.default_bin_dir() / "demo").exists()
    assert (platform.default_prefix() / "demo" / "bin" / "demo").exists()


def test_run_captures_the_version_on_the_original_manifest(demo_manifest):
    manifest, _ = demo_manifest

    installer.run(manifest, confirm=False)

    assert manifest["steps"][-2]["captured_version"] == "demo 1.2.3"


def test_run_refuses_to_prompt_without_a_terminal(demo_manifest, monkeypatch):
    manifest, _ = demo_manifest

    class NotATerminal:
        def isatty(self) -> bool:
            return False

        def readline(self) -> str:
            return ""

    monkeypatch.setattr(sys, "stdin", NotATerminal())

    with pytest.raises(SystemExit, match="--yes"):
        installer.run(manifest, confirm=True)


def test_run_rejects_an_unknown_step_type():
    manifest = {"tool": "demo", "steps": [{"type": "teleport"}]}

    with pytest.raises(SystemExit, match="tipo desconocido"):
        installer.run(manifest, confirm=False)


def test_verify_fails_with_a_clear_message_for_a_missing_file(monkeypatch):
    step = {"type": "verify", "file": "/nonexistent/file.bin", "sha256": "0" * 64}

    with pytest.raises(SystemExit, match="no existe el archivo"):
        installer._verify(step, {})


def test_verify_rejects_a_wrong_checksum(tmp_path):
    target = tmp_path / "file.bin"
    target.write_text("data")
    step = {"type": "verify", "file": str(target), "sha256": "0" * 64}

    with pytest.raises(SystemExit, match="checksum inválido"):
        installer._verify(step, {})


def test_verify_accepts_the_right_checksum(tmp_path):
    import hashlib

    target = tmp_path / "file.bin"
    target.write_text("data")
    step = {"type": "verify", "file": str(target), "sha256": hashlib.sha256(b"data").hexdigest()}

    assert installer._verify(step, {}) is None


def test_move_step_reports_a_missing_source(tmp_path):
    step = {"type": "move", "source": str(tmp_path / "absent"), "dest": str(tmp_path / "dest")}

    with pytest.raises(SystemExit, match="no existe el origen"):
        installer._move(step, {})


def test_uninstall_removes_shim_and_payload(demo_manifest):
    manifest, _ = demo_manifest
    installer.run(manifest, confirm=False)
    payload = platform.default_prefix() / "demo"

    installer.uninstall(manifest, bin_dir=str(platform.default_bin_dir()), prefix=str(platform.default_prefix()))

    assert not (platform.default_bin_dir() / "demo").exists()
    assert not payload.exists()


def test_run_passes_scope_to_path_steps(demo_manifest, monkeypatch):
    manifest, _ = demo_manifest
    seen: list[str] = []
    monkeypatch.setattr(installer.environment, "add_path", lambda value, scope="machine": seen.append(scope) or True)

    installer.run(manifest, confirm=False, scope="user")

    assert seen == ["user"]


def test_run_applies_bin_dir_and_prefix_translation(demo_manifest, tmp_path):
    manifest, _ = demo_manifest
    bin_dir = tmp_path / "custombin"
    prefix = tmp_path / "customprefix"

    installer.run(manifest, confirm=False, bin_dir=str(bin_dir), prefix=str(prefix))

    assert (bin_dir / "demo").exists()
    assert (prefix / "demo" / "bin" / "demo").exists()
    # the manifest itself must not be rewritten by the run
    assert manifest["steps"][2]["dest"] == "~/.local/share/portbin/tools/demo"


def test_run_step_warns_when_the_command_fails(capfd):
    step = {"type": "run", "command": "exit 3", "capture": True}

    installer._run(step, {})

    assert "paso run falló" in capfd.readouterr().err
    assert "captured_version" not in step


def test_run_step_captures_the_first_line(capfd):
    step = {"type": "run", "command": "printf 'demo 9.9.9\\nsecond line\\n'", "capture": True}

    installer._run(step, {})

    assert step["captured_version"] == "demo 9.9.9"
