from __future__ import annotations

import sys

import pytest

from portbin import downloader, use


@pytest.fixture
def pbx_tool(tool_payload, make_tar, write_manifest):
    """A manifest whose binary lives in ``bin/`` and is run through pbx."""
    other = tool_payload / "bin" / "other"
    other.write_text("#!/bin/sh\nexit 3\n")
    other.chmod(0o755)
    archive = make_tar(tool_payload)
    manifest = {
        "tool": "demo",
        "platform": "universal",
        "pbx": {"bin_dir": "bin"},
        "steps": [{"type": "download", "url": archive.as_uri(), "dest": "%TEMP%/portbin/demo.tar.gz"}],
    }
    write_manifest("demo", manifest)
    return manifest, archive


@pytest.fixture
def pbx_command_tool(tool_payload, make_tar, write_manifest):
    archive = make_tar(tool_payload)
    manifest = {
        "tool": "demo",
        "platform": "universal",
        "pbx": {"command": "bin/demo"},
        "steps": [{"type": "download", "url": archive.as_uri(), "dest": "%TEMP%/portbin/demo.tar.gz"}],
    }
    write_manifest("demo", manifest)
    return manifest, archive


def test_use_runs_the_requested_binary(pbx_tool, capfd):
    assert use.use("demo", ["demo", "--version"]) == 0
    assert "demo 1.2.3" in capfd.readouterr().out


def test_use_returns_the_binary_exit_code(pbx_tool):
    assert use.use("demo", ["other"]) == 3


def test_use_resolves_a_binary_without_an_exe_suffix_on_posix(pbx_tool):
    assert not use.platform.is_windows()
    assert use.use("demo", ["demo"]) == 0


def test_use_keeps_the_download_in_the_pbx_cache(pbx_tool):
    use.use("demo", ["demo"])

    cache = use.cache_dir() / "demo"
    assert (cache / "bin" / "demo").exists()


def test_use_downloads_only_once(pbx_tool, monkeypatch):
    calls: list[str] = []
    real = downloader.download
    monkeypatch.setattr(downloader, "download", lambda url, dest, progress=None: calls.append(url) or real(url, dest))

    use.use("demo", ["demo"])
    use.use("demo", ["demo"])

    assert len(calls) == 1


def test_use_records_the_available_binaries(pbx_tool):
    use.use("demo", ["demo"])

    record = use._load_record()
    assert record["tools"]["demo"]["bin_dir"] == "bin"
    assert "demo" in record["tools"]["demo"]["bins"]
    assert "other" in record["tools"]["demo"]["bins"]


def test_use_supports_a_fixed_command(pbx_command_tool):
    assert use.use("demo", ["--flag"]) == 0


def test_use_requires_a_binary_argument_for_a_bin_dir_tool(pbx_tool):
    with pytest.raises(SystemExit, match="requiere el nombre de un binario"):
        use.use("demo", [])


def test_use_refuses_a_manifest_without_pbx(write_manifest):
    write_manifest("plain", {"tool": "plain", "platform": "universal", "pbx": None,
                             "steps": [{"type": "shim", "name": "plain", "command": "/bin/true"}]})

    with pytest.raises(SystemExit, match="no define"):
        use.use("plain", [])


def test_use_reports_a_missing_download_step(write_manifest):
    write_manifest("nofiles", {"tool": "nofiles", "platform": "universal", "pbx": {"command": "bin/x"},
                               "steps": [{"type": "shim", "name": "nofiles", "command": "/bin/true"}]})

    with pytest.raises(SystemExit, match="no tiene paso 'download'"):
        use.use("nofiles", [])


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.invalid/tool.tar.gz", "tool.tar.gz"),
        ("https://example.invalid/tool.zip?token=abc", "tool.zip"),
        ("https://example.invalid/dir/", "dir"),
        ("https://example.invalid", "example.invalid"),
    ],
)
def test_asset_name(url, expected):
    assert use._asset_name(url) == expected


def test_list_pbx_shows_the_tool(pbx_tool, capsys):
    assert use.list_pbx() == 0
    assert "demo" in capsys.readouterr().out


def test_list_pbx_without_pbx_tools(monkeypatch, capsys):
    monkeypatch.setattr(use.metadata, "_index_entries", lambda: [])

    assert use.list_pbx() == 0
    assert "sin herramientas" in capsys.readouterr().out


def test_remove_clears_the_cache(pbx_tool, capsys):
    use.use("demo", ["demo"])

    assert use.remove("demo") == 0

    assert not (use.cache_dir() / "demo").exists()
    assert "demo" not in use._load_record()["tools"]


def test_remove_without_a_cache(pbx_tool, capsys):
    assert use.remove("demo") == 0
    assert "sin cache" in capsys.readouterr().out


def test_clean_all(pbx_tool, capsys):
    use.use("demo", ["demo"])

    assert use.clean_all() == 0

    assert not use.cache_dir().exists()
    assert use._load_record() == {"tools": {}}
    assert "cache pbx limpiado" in capsys.readouterr().out


def test_load_record_survives_a_corrupt_file():
    use.record_path().parent.mkdir(parents=True, exist_ok=True)
    use.record_path().write_text("{broken", encoding="utf-8")

    assert use._load_record() == {"tools": {}}


def test_record_path_is_inside_the_temp_dir():
    assert use.cache_dir().parent == use.platform.temp_dir() / "portbin"
    assert use.record_path().parent == use.platform.temp_dir() / "portbin"


def test_pbx_entry_point_is_importable():
    from portbin import pbx

    assert pbx.build_parser().prog == "pbx"
    assert sys.platform
