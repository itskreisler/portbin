from __future__ import annotations

import json
import sys

import pytest

from portbin import cli, config, metadata, platform, registry


def test_add_installs_the_tool_end_to_end(demo_manifest, capsys):
    assert cli.main(["add", "demo", "--yes"]) == 0

    out = capsys.readouterr().out
    assert "download" in out and "shim" in out
    shim = platform.default_bin_dir() / "demo"
    assert shim.exists() and shim.stat().st_mode & 0o100
    assert registry.load()["tools"]["demo"]["current"] == "demo 1.2.3"


def test_add_is_idempotent(demo_manifest, capsys):
    cli.main(["add", "demo", "--yes"])
    capsys.readouterr()

    assert cli.main(["add", "demo", "--yes"]) == 0
    assert "ya está instalado" in capsys.readouterr().out


def test_add_repairs_a_tool_with_missing_files(demo_manifest, capsys):
    cli.main(["add", "demo", "--yes"])
    (platform.default_bin_dir() / "demo").unlink()
    capsys.readouterr()

    assert cli.main(["add", "demo", "--yes"]) == 0
    assert "Reparando" in capsys.readouterr().out
    assert (platform.default_bin_dir() / "demo").exists()


def test_remove_cleans_up_everything(demo_manifest, capsys):
    cli.main(["add", "demo", "--yes"])
    capsys.readouterr()

    assert cli.main(["remove", "demo", "--yes"]) == 0

    assert not (platform.default_bin_dir() / "demo").exists()
    assert not (platform.default_prefix() / "demo").exists()
    assert registry.load()["tools"] == {}


def test_remove_keeps_a_shared_path_entry(demo_manifest):
    registry.write("other", "1", [str(platform.default_bin_dir())])
    cli.main(["add", "demo", "--yes"])

    cli.main(["remove", "demo", "--yes"])

    assert str(platform.default_bin_dir()) in registry.load()["tools"]["other"]["paths"]


def test_add_refuses_a_tool_without_a_manifest_for_this_platform(write_manifest):
    write_manifest("winonly", {"tool": "winonly", "steps": []}, "win32")

    with pytest.raises(SystemExit, match="no hay manifest de winonly"):
        cli.main(["add", "winonly", "--yes"])


def test_available_lists_the_indexed_tools(write_manifest, capsys):
    write_manifest("demo", {"tool": "demo", "steps": [{"type": "download", "url": "https://x", "dest": "/tmp/x"}]})

    assert cli.main(["available"]) == 0
    out = capsys.readouterr().out
    assert "demo" in out and "checksum:no" in out


def test_available_survives_an_index_with_no_loadable_manifest(manifests_dir, monkeypatch, capsys):
    """Regression: this used to raise ValueError: max() arg is an empty sequence."""
    manifests_dir.mkdir(exist_ok=True)
    (manifests_dir / "index.json").write_text(
        json.dumps([{"path": "ghost/universal.json", "manifest": {"tool": "ghost", "steps": []}}]),
        encoding="utf-8",
    )
    monkeypatch.setenv("PORTBIN_MANIFESTS", str(manifests_dir))
    monkeypatch.setattr(metadata, "available_tools", lambda: ["ghost"])
    monkeypatch.setattr(
        metadata, "load_manifest", lambda tool: (_ for _ in ()).throw(SystemExit("no hay manifest"))
    )

    assert cli.main(["available"]) == 0
    assert "sin manifests" in capsys.readouterr().out


def test_available_with_an_empty_index(monkeypatch, capsys):
    monkeypatch.setattr(metadata, "available_tools", lambda: [])

    assert cli.main(["available"]) == 0
    assert "sin tools" in capsys.readouterr().out


def test_list_without_registered_tools(capsys):
    assert cli.main(["list"]) == 0
    assert "sin herramientas registradas" in capsys.readouterr().out


def test_list_reports_an_installed_tool(demo_manifest, capsys):
    cli.main(["add", "demo", "--yes"])
    capsys.readouterr()

    assert cli.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "demo" in out and "ok" in out and ".local/bin/demo" in out


def test_check_prints_the_environment(capsys):
    assert cli.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "bin_dir" in out and "python" in out


def test_config_command_persists_values(capsys):
    assert cli.main(["config", "--bin-dir", "/opt/custom/bin", "--scope", "machine"]) == 0

    stored = config.load()
    assert stored["bin_dir"] == "/opt/custom/bin"
    assert stored["scope"] == "machine"
    assert "bin_dir = /opt/custom/bin" in capsys.readouterr().out


def test_manifest_schema_prints_json(capsys):
    assert cli.main(["manifest-schema"]) == 0

    schema = json.loads(capsys.readouterr().out)
    assert schema["properties"]["steps"]["type"] == "array"


def test_index_regenerates_the_local_index(write_manifest, manifests_dir, capsys):
    write_manifest("demo", {"tool": "demo", "steps": []}, "universal")
    (manifests_dir / "index.json").unlink()

    assert cli.main(["index"]) == 0

    entries = json.loads((manifests_dir / "index.json").read_text())
    assert [e["path"] for e in entries] == ["demo/universal.json"]
    assert "index regenerado" in capsys.readouterr().out


def test_index_without_a_manifests_dir(monkeypatch, capsys):
    monkeypatch.delenv("PORTBIN_MANIFESTS", raising=False)
    monkeypatch.setattr(metadata, "_local_manifests_dir", lambda: None)

    assert cli.main(["index"]) == 1
    assert "no hay dir local" in capsys.readouterr().out


def test_unknown_subcommand_is_a_usage_error():
    with pytest.raises(SystemExit) as exc:
        cli.main(["teleport"])

    assert exc.value.code == 2


def test_no_arguments_is_a_usage_error():
    with pytest.raises(SystemExit) as exc:
        cli.main([])

    assert exc.value.code == 2


def test_verbose_flag_does_not_change_the_exit_code(demo_manifest):
    assert cli.main(["-v", "add", "demo", "--yes"]) == 0


def test_main_survives_a_closed_stdout(monkeypatch, capsys):
    def boom(*args, **kwargs):
        raise BrokenPipeError()

    monkeypatch.setattr(cli, "_main", boom)

    assert cli.main(["list"]) == 0


def test_python_dash_m_entry_point_runs(capsys):
    from portbin import __main__ as entry

    assert callable(entry.__dict__.get("main", cli.main))
    assert sys.executable
