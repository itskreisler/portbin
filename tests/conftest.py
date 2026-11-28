"""Shared fixtures for the portbin test suite.

The suite is offline: archives are built in the test's own temporary directory and
served through ``file://`` URLs or a throwaway HTTP server on localhost.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tarfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from portbin import metadata, platform  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Point HOME, XDG_CONFIG_HOME and TMPDIR at the test's temporary directory."""
    home = tmp_path / "home"
    home.mkdir()
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("TMPDIR", str(tmp))
    # register PATH for restoration: steps may append to it through os.environ
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))
    for name in ("TEMP", "TMP"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("PORTBIN_MANIFESTS", raising=False)
    monkeypatch.setattr(metadata, "CACHE_DIR", tmp_path / "config" / "portbin")
    monkeypatch.setattr(metadata, "CACHE_MANIFESTS", tmp_path / "config" / "portbin" / "manifests")
    monkeypatch.setattr(platform, "default_bin_dir", lambda: home / ".local" / "bin")
    return home


@pytest.fixture
def tool_payload(tmp_path):
    """Build ``demo-1.2.3/bin/demo`` (a runnable shell script) and return its root."""
    root = tmp_path / "build" / "demo-1.2.3"
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True)
    exe = bin_dir / "demo"
    exe.write_text("#!/bin/sh\necho demo 1.2.3\n", encoding="utf-8")
    exe.chmod(0o755)
    return root


@pytest.fixture
def make_tar(tmp_path):
    """Create a ``.tar.gz`` archive containing ``tool_payload`` under its own directory."""
    def build(source: Path, name: str = "demo-1.2.3.tar.gz", arcname: str | None = None) -> Path:
        archive = tmp_path / name
        with tarfile.open(archive, "w:gz") as tf:
            tf.add(source, arcname=arcname or source.name)
        return archive
    return build


@pytest.fixture
def make_zip(tmp_path):
    def build(files: dict[str, str], name: str = "payload.zip") -> Path:
        archive = tmp_path / name
        with zipfile.ZipFile(archive, "w") as zf:
            for member, content in files.items():
                zf.writestr(member, content)
        return archive
    return build


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def manifests_dir(tmp_path):
    """Create a manifests directory and point ``PORTBIN_MANIFESTS`` at it."""
    root = tmp_path / "manifests"
    root.mkdir()
    return root


@pytest.fixture
def write_manifest(manifests_dir, monkeypatch):
    """Write ``<tool>/<platform>.json`` and rebuild ``index.json``."""
    monkeypatch.setenv("PORTBIN_MANIFESTS", str(manifests_dir))

    def write(tool: str, manifest: dict, plat: str = "universal") -> Path:
        folder = manifests_dir / tool
        folder.mkdir(exist_ok=True)
        path = folder / f"{plat}.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        entries = [
            {"path": p.relative_to(manifests_dir).as_posix(), "manifest": json.loads(p.read_text(encoding="utf-8"))}
            for p in sorted(manifests_dir.glob("*/*.json"))
        ]
        (manifests_dir / "index.json").write_text(json.dumps(entries), encoding="utf-8")
        return path

    return write


@pytest.fixture
def demo_manifest(tool_payload, make_tar, tmp_path, write_manifest):
    """Install a synthetic tool end to end and return (manifest, archive)."""
    archive = make_tar(tool_payload)
    manifest = {
        "tool": "demo",
        "platform": platform_name(),
        "version": "1.2.3",
        "steps": [
            {"type": "download", "url": archive.as_uri(), "dest": "%TEMP%/portbin/demo.tar.gz"},
            {"type": "verify", "file": "%TEMP%/portbin/demo.tar.gz", "sha256": sha256(archive)},
            {"type": "extract", "archive": "%TEMP%/portbin/demo.tar.gz",
             "dest": "~/.local/share/portbin/tools/demo"},
            {"type": "shim", "name": "demo",
             "command": "~/.local/share/portbin/tools/demo/bin/demo", "scope": "user"},
            {"type": "run", "command": "~/.local/share/portbin/tools/demo/bin/demo --version", "capture": True},
            {"type": "path", "value": "~/.local/bin", "scope": "user"},
        ],
    }
    write_manifest("demo", manifest, platform_name())
    return manifest, archive


def platform_name() -> str:
    return "universal"


class _Server:
    def __init__(self) -> None:
        self._servers: list[tuple[ThreadingHTTPServer, threading.Thread]] = []

    def serve(self, body: bytes, *, declared_length: int | None = None, status: int = 200) -> str:
        length = len(body) if declared_length is None else declared_length

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - http.server API
                self.send_response(status)
                self.send_header("Content-Length", str(length))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                return

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self._servers.append((httpd, thread))
        return f"http://127.0.0.1:{httpd.server_address[1]}/file.bin"

    def close(self) -> None:
        for httpd, thread in self._servers:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)
        self._servers.clear()


@pytest.fixture
def http_server():
    server = _Server()
    yield server
    server.close()
