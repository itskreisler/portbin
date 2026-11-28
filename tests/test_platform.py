from __future__ import annotations

from pathlib import Path

import pytest

from portbin import platform


def test_expand_reads_windows_style_placeholders(monkeypatch):
    monkeypatch.setenv("DEMO_ROOT", "/opt/demo")
    assert platform.expand("%DEMO_ROOT%/bin/tool") == "/opt/demo/bin/tool"


def test_expand_leaves_unknown_placeholders_alone(monkeypatch):
    monkeypatch.delenv("PORTBIN_NOPE", raising=False)
    assert platform.expand("%PORTBIN_NOPE%/x") == "%PORTBIN_NOPE%/x"


def test_expand_maps_temp_to_the_platform_temp_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("TEMP", raising=False)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    assert platform.expand("%TEMP%/portbin/x") == f"{tmp_path}/portbin/x"


def test_expand_reads_dollar_placeholders(monkeypatch):
    monkeypatch.setenv("DEMO_ROOT", "/opt/demo")
    assert platform.expand("$DEMO_ROOT/bin") == "/opt/demo/bin"


def test_expand_expands_a_leading_tilde():
    assert platform.expand("~/bin")
    assert "~" not in platform.expand("~/bin")


def test_temp_dir_prefers_tmpdir_on_posix(monkeypatch, tmp_path):
    monkeypatch.setattr(platform, "is_windows", lambda: False)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("TEMP", "/should/not/win")
    assert platform.temp_dir() == tmp_path


def test_temp_dir_falls_back_to_tmp_on_posix(monkeypatch):
    monkeypatch.setattr(platform, "is_windows", lambda: False)
    for name in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.delenv(name, raising=False)
    assert platform.temp_dir() == Path("/tmp")


def test_expand_command_keeps_quoted_arguments(monkeypatch):
    monkeypatch.setenv("DEMO_ROOT", "/opt/my tools")
    assert platform.expand_command('"%DEMO_ROOT%/ffmpeg" -version') == '"/opt/my tools/ffmpeg" -version'


def test_expand_command_keeps_internal_spacing(monkeypatch):
    monkeypatch.setenv("DEMO_ROOT", "/opt/demo")
    assert platform.expand_command("run   %DEMO_ROOT%/x") == "run   /opt/demo/x"


def test_split_command_honours_quotes():
    assert platform.split_command('"my tool" --flag "two words"') == ["my tool", "--flag", "two words"]


def test_shim_name_is_platform_specific(monkeypatch):
    monkeypatch.setattr(platform, "is_windows", lambda: False)
    assert platform.shim_name("demo") == "demo"
    monkeypatch.setattr(platform, "is_windows", lambda: True)
    assert platform.shim_name("demo") == "demo.cmd"


def test_binary_name_appends_exe_only_on_windows(monkeypatch):
    monkeypatch.setattr(platform, "is_windows", lambda: False)
    assert platform.binary_name("gcc") == "gcc"
    monkeypatch.setattr(platform, "is_windows", lambda: True)
    assert platform.binary_name("gcc") == "gcc.exe"
    assert platform.binary_name("gcc.exe") == "gcc.exe"


def test_shim_path_uses_the_platform_name(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "is_windows", lambda: False)
    assert platform.shim_path(tmp_path, "demo") == tmp_path / "demo"


def test_translate_path_rewrites_prefix_and_bin_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "default_bin_dir", lambda: Path("/home/u/.local/bin"))
    monkeypatch.setattr(platform, "default_prefix", lambda: Path("/home/u/.local/share/portbin/tools"))
    out = platform.translate_path(
        "/home/u/.local/share/portbin/tools/x/bin", bin_dir=str(tmp_path / "bin"), prefix=str(tmp_path / "tools")
    )
    assert out == str(tmp_path / "tools" / "x" / "bin")


def test_translate_path_leaves_unrelated_paths_alone(tmp_path):
    value = "/opt/other/tool"
    assert platform.translate_path(value, bin_dir=str(tmp_path / "bin"), prefix=str(tmp_path)) == value


def test_translate_command_keeps_quoting_and_swaps_the_bin_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "default_bin_dir", lambda: Path("/home/u/.local/bin"))
    out = platform.translate_command('"/home/u/.local/bin/my tool" --flag', bin_dir=str(tmp_path))
    assert out == f'"{tmp_path}/my tool" --flag'


def test_info_reports_the_running_platform():
    info = platform.info()
    assert info["python"] and info["home"] and info["os"]


@pytest.mark.parametrize("value", ["", "0", "root"])
def test_is_admin_always_returns_a_bool(value):
    assert isinstance(platform.is_admin(), bool)
