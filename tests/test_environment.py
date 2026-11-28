from __future__ import annotations

import os

import pytest

from portbin import environment


@pytest.fixture
def posix(monkeypatch):
    monkeypatch.setattr(environment, "is_windows", lambda: False)
    monkeypatch.delenv("Path", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")


def test_path_contains_reads_the_posix_path_variable(posix):
    assert environment.path_contains("/usr/bin")
    assert not environment.path_contains("/opt/missing")


def test_add_path_appends_with_the_platform_separator(posix):
    assert environment.add_path("/opt/newtool") is True
    assert os.environ["PATH"].split(os.pathsep) == ["/usr/bin", "/bin", "/opt/newtool"]


def test_add_path_does_not_create_a_windows_style_variable(posix):
    environment.add_path("/opt/newtool")
    assert "Path" not in os.environ


def test_add_path_is_idempotent(posix):
    environment.add_path("/opt/newtool")
    assert environment.add_path("/opt/newtool") is False
    assert os.environ["PATH"].count("/opt/newtool") == 1


def test_add_path_ignores_a_trailing_slash(posix):
    environment.add_path("/opt/newtool/")
    assert environment.add_path("/opt/newtool") is False


def test_posix_paths_are_case_sensitive(monkeypatch, posix):
    monkeypatch.setenv("PATH", "/opt/Tool")
    assert not environment.path_contains("/opt/tool")


def test_remove_path_drops_only_the_target(posix):
    environment.add_path("/opt/newtool")

    assert environment.remove_path("/opt/newtool") is True
    assert os.environ["PATH"].split(os.pathsep) == ["/usr/bin", "/bin"]


def test_remove_path_reports_when_nothing_changed(posix):
    assert environment.remove_path("/opt/absent") is False


def test_set_and_del_var_use_the_process_environment(posix, monkeypatch):
    environment.set_var("PORTBIN_TEST", "1")
    assert os.environ["PORTBIN_TEST"] == "1"
    environment.del_var("PORTBIN_TEST")
    assert "PORTBIN_TEST" not in os.environ


# --- Windows registry path handling, exercised through a fake registry ---------

@pytest.fixture
def fake_registry(monkeypatch):
    state: dict[str, list[str]] = {"machine": [], "user": []}
    monkeypatch.setattr(environment, "is_windows", lambda: True)
    monkeypatch.setattr(environment, "_read_reg_path", lambda scope: list(state[scope]))
    monkeypatch.setattr(environment, "_write_reg_path", lambda scope, entries: state.__setitem__(scope, list(entries)))
    monkeypatch.setattr(environment, "_broadcast", lambda: None)
    return state


def test_windows_path_compares_case_insensitively(fake_registry):
    fake_registry["machine"] = [r"C:\Tools\Bin"]

    assert environment.path_contains(r"c:\tools\bin", scope="machine")
    assert environment.path_contains(r"C:/Tools/BIN", scope="machine")


def test_windows_add_path_writes_to_the_requested_scope(fake_registry):
    assert environment.add_path(r"C:\NewTool", scope="user") is True
    assert fake_registry["user"] == [r"C:\NewTool"]
    assert fake_registry["machine"] == []


def test_windows_add_path_is_idempotent(fake_registry):
    environment.add_path(r"C:\NewTool", scope="machine")
    assert environment.add_path(r"c:\newtool", scope="machine") is False


def test_windows_remove_path(fake_registry):
    fake_registry["machine"] = [r"C:\A", r"C:\B"]

    assert environment.remove_path(r"c:\a", scope="machine") is True
    assert fake_registry["machine"] == [r"C:\B"]
