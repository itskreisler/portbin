from __future__ import annotations

import json
import sys

import pytest

from portbin import metadata


def _entry(path: str, manifest: dict) -> dict:
    return {"path": path, "manifest": manifest}


def _download_step() -> dict:
    return {"type": "download", "url": "https://example.invalid/x", "dest": "/tmp/x"}


def test_select_manifest_prefers_the_current_platform(monkeypatch):
    monkeypatch.setattr(metadata, "_current_platform", lambda: "linux")
    entries = [
        _entry("demo/win32.json", {"tool": "demo", "platform": "win32"}),
        _entry("demo/linux.json", {"tool": "demo", "platform": "linux"}),
    ]

    assert metadata._select_manifest(entries, "demo")["platform"] == "linux"


def test_select_manifest_falls_back_to_universal(monkeypatch):
    monkeypatch.setattr(metadata, "_current_platform", lambda: "darwin")
    entries = [
        _entry("demo/win32.json", {"tool": "demo", "platform": "win32"}),
        _entry("demo/universal.json", {"tool": "demo", "platform": "universal"}),
    ]

    assert metadata._select_manifest(entries, "demo")["platform"] == "universal"


def test_select_manifest_refuses_another_platform(monkeypatch):
    monkeypatch.setattr(metadata, "_current_platform", lambda: "linux")
    entries = [
        _entry("demo/win32.json", {"tool": "demo"}),
        _entry("demo/darwin.json", {"tool": "demo"}),
    ]

    with pytest.raises(SystemExit, match="disponible: darwin, win32"):
        metadata._select_manifest(entries, "demo")


def test_select_manifest_returns_none_for_an_unknown_tool():
    assert metadata._select_manifest([_entry("demo/linux.json", {"tool": "demo"})], "other") is None


def test_available_tools_lists_each_tool_once(write_manifest):
    write_manifest("zeta", {"tool": "zeta", "steps": []}, "universal")
    write_manifest("alpha", {"tool": "alpha", "steps": []}, "universal")

    assert metadata.available_tools() == ["alpha", "zeta"]


def test_load_manifest_from_the_local_index(write_manifest):
    write_manifest("demo", {"tool": "demo", "version": "1.0", "steps": [_download_step()]}, "universal")

    assert metadata.load_manifest("demo")["version"] == "1.0"


def test_load_manifest_falls_back_to_the_manifest_files(write_manifest, manifests_dir):
    write_manifest("demo", {"tool": "demo", "version": "2.0", "steps": [_download_step()]}, "universal")
    (manifests_dir / "index.json").unlink()

    assert metadata.load_manifest("demo")["version"] == "2.0"


def test_load_manifest_refuses_a_foreign_platform(write_manifest, manifests_dir):
    write_manifest("winonly", {"tool": "winonly", "steps": [_download_step()]}, "win32")
    (manifests_dir / "index.json").unlink()

    with pytest.raises(SystemExit, match="no hay manifest de winonly"):
        metadata.load_manifest("winonly")


def test_load_manifest_validates_the_schema(write_manifest, manifests_dir):
    write_manifest("broken", {"steps": [{"type": "nope"}]}, "universal")
    (manifests_dir / "index.json").unlink()

    with pytest.raises(SystemExit, match="manifest inválido"):
        metadata.load_manifest("broken")


def test_load_manifest_reports_a_missing_tool():
    with pytest.raises(SystemExit, match="manifest no encontrado"):
        metadata.load_manifest("absent")


def test_load_manifest_refuses_a_placeholder(write_manifest):
    write_manifest("placeholder", {"tool": "placeholder", "platform": "universal", "steps": []}, "universal")

    with pytest.raises(SystemExit, match="no tiene pasos"):
        metadata.load_manifest("placeholder")


def test_require_steps_passes_a_real_manifest():
    manifest = {"tool": "demo", "steps": [_download_step()]}

    assert metadata._require_steps(manifest, "demo") is manifest


def test_current_version_reads_the_capture_step():
    manifest = {"steps": [{"type": "shim"}, {"type": "run", "capture": True, "captured_version": "1.2.3"}]}

    assert metadata.current_version_from(manifest) == "1.2.3"


def test_current_version_is_none_without_a_capture_step():
    assert metadata.current_version_from({"steps": [{"type": "shim"}]}) is None


def test_normalize_index_handles_both_shapes():
    assert metadata._normalize_index([{"path": "a/b.json"}]) == [{"path": "a/b.json"}]
    assert metadata._normalize_index({"tools": {}}) == []
    assert metadata._normalize_index("nope") == []
    assert metadata._normalize_index([1, {"path": "x"}]) == [{"path": "x"}]


def test_tool_and_platform_of_a_manifest_path():
    assert metadata._tool_of("ffmpeg/linux.json") == "ffmpeg"
    assert metadata._platform_of("ffmpeg/linux.json") == "linux"
    assert metadata._tool_of("") == ""


def test_current_platform_is_sys_platform():
    assert metadata._current_platform() == sys.platform


def test_local_manifests_dir_honours_the_override(manifests_dir, monkeypatch):
    monkeypatch.setenv("PORTBIN_MANIFESTS", str(manifests_dir))

    assert metadata._local_manifests_dir() == manifests_dir


def test_index_reads_the_local_index_file(write_manifest, manifests_dir):
    write_manifest("demo", {"tool": "demo", "steps": []}, "universal")

    entries = metadata.index()

    assert [e["path"] for e in entries] == ["demo/universal.json"]
    assert json.loads((manifests_dir / "index.json").read_text())[0]["manifest"]["tool"] == "demo"
