from __future__ import annotations

import json
import os

import pytest

from portbin import config, registry


def test_config_root_honours_xdg_config_home(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

    assert config.root() == tmp_path / "xdg" / "portbin"
    assert config.path() == tmp_path / "xdg" / "portbin" / "portbin.json"


def test_config_root_falls_back_to_dot_config(monkeypatch, tmp_path):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    assert config.root() == tmp_path / ".config" / "portbin"


def test_defaults_point_at_the_home_directory(tmp_path):
    defaults = config.defaults()

    assert defaults["scope"] == "user"
    assert defaults["bin_dir"].startswith(str(tmp_path))
    assert defaults["repo"].startswith("https://")


def test_save_and_load_roundtrip():
    config.save(scope="machine", bin_dir="/opt/bin", prefix="/opt/tools", repo="https://example.invalid")

    stored = config.load()

    assert stored["scope"] == "machine"
    assert stored["bin_dir"] == "/opt/bin"
    assert stored["prefix"] == "/opt/tools"
    assert stored["repo"] == "https://example.invalid"
    assert json.loads(config.path().read_text())["prefix"] == "/opt/tools"


def test_save_ignores_empty_values():
    before = config.load()["bin_dir"]

    config.save(bin_dir="")

    assert config.load()["bin_dir"] == before


def test_load_replaces_an_empty_repo_with_the_default(tmp_path):
    config.path().parent.mkdir(parents=True, exist_ok=True)
    config.path().write_text(json.dumps({"repo": ""}), encoding="utf-8")

    assert config.load()["repo"] == config.DEFAULT_REPO


def test_merge_prefers_explicit_arguments():
    config.save(scope="user", bin_dir="/opt/bin", prefix="/opt/tools")

    merged = config.merge(scope="machine", bin_dir=None, prefix="/other")

    assert merged == {"scope": "machine", "bin_dir": "/opt/bin", "prefix": "/other"}


def test_registry_load_returns_an_empty_store():
    assert registry.load() == {"tools": {}}


def test_registry_write_and_read():
    registry.write("demo", "1.2.3", ["/opt/bin"], bin_dir="/opt/bin", prefix="/opt/tools")

    data = registry.load()

    assert data["tools"]["demo"] == {
        "current": "1.2.3",
        "paths": ["/opt/bin"],
        "bin_dir": "/opt/bin",
        "prefix": "/opt/tools",
    }


def test_registry_write_keeps_other_tools():
    registry.write("one", "1")
    registry.write("two", "2")

    assert set(registry.load()["tools"]) == {"one", "two"}


def test_registry_remove():
    registry.write("one", "1")
    registry.write("two", "2")

    registry.remove("one")

    assert set(registry.load()["tools"]) == {"two"}


def test_registry_remove_of_an_unknown_tool_is_a_no_op():
    registry.write("one", "1")

    registry.remove("absent")

    assert set(registry.load()["tools"]) == {"one"}


def test_registry_load_rejects_a_corrupt_file():
    registry.metadata.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (registry.metadata.CACHE_DIR / "tools.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        registry.load()


def test_registry_write_creates_the_cache_dir(tmp_path, monkeypatch):
    target = tmp_path / "deep" / "nested"
    monkeypatch.setattr(registry.metadata, "CACHE_DIR", target)

    registry.write("demo", "1")

    assert (target / "tools.json").exists()


def test_checksum_verification_roundtrip(tmp_path):
    import hashlib

    from portbin import checksum

    target = tmp_path / "file.bin"
    target.write_bytes(b"payload")
    digest = hashlib.sha256(b"payload").hexdigest()

    assert checksum.verify(target, digest)
    assert checksum.verify(target, digest.upper())
    assert not checksum.verify(target, "0" * 64)
    assert checksum.sha256_file(target) == digest


def test_checksum_of_an_empty_file(tmp_path):
    import hashlib

    from portbin import checksum

    target = tmp_path / "empty.bin"
    target.write_bytes(b"")

    assert checksum.sha256_file(target) == hashlib.sha256(b"").hexdigest()


def test_environment_variables_are_not_written_to_the_config(monkeypatch):
    monkeypatch.setenv("PORTBIN_TEST_TOKEN", "secret")

    config.save(scope="user")

    assert "secret" not in config.path().read_text()
    assert os.environ["PORTBIN_TEST_TOKEN"] == "secret"
