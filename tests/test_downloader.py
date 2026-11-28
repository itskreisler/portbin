from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from portbin import downloader


@pytest.fixture
def no_curl(monkeypatch):
    """Behave like a POSIX box without curl, so urllib is exercised."""
    monkeypatch.setattr(downloader, "_curl_binary", lambda: None)


@pytest.mark.usefixtures("no_curl")
def test_download_from_a_file_url_writes_the_body(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"payload")
    dest = tmp_path / "out" / "copy.bin"

    downloader.download(source.as_uri(), dest)

    assert dest.read_bytes() == b"payload"
    assert not dest.with_name(dest.name + ".part").exists()


@pytest.mark.usefixtures("no_curl")
def test_download_reports_progress_with_the_bytes(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"x" * 4096)
    seen: list[bytes] = []

    downloader.download(source.as_uri(), tmp_path / "out.bin", progress=seen.append)

    assert b"".join(seen) == b"x" * 4096


@pytest.mark.usefixtures("no_curl")
def test_download_works_over_http(http_server, tmp_path):
    url = http_server.serve(b"hello world")
    dest = tmp_path / "out.bin"

    downloader.download(url, dest)

    assert dest.read_bytes() == b"hello world"


@pytest.mark.usefixtures("no_curl")
def test_download_rejects_a_truncated_body(http_server, tmp_path):
    url = http_server.serve(b"short", declared_length=50)
    dest = tmp_path / "out.bin"

    with pytest.raises(RuntimeError, match="incompleta"):
        downloader.download(url, dest)

    assert not dest.exists()
    assert not dest.with_name(dest.name + ".part").exists()


@pytest.mark.usefixtures("no_curl")
def test_download_reports_http_errors_with_the_status(http_server, tmp_path):
    url = http_server.serve(b"nope", status=404)

    with pytest.raises(RuntimeError, match="HTTP 404"):
        downloader.download(url, tmp_path / "out.bin")


def test_download_falls_back_to_urllib_when_curl_fails(monkeypatch, tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"from urllib")
    dest = tmp_path / "out.bin"

    monkeypatch.setattr(downloader, "_curl_binary", lambda: "curl")

    def broken(*args, **kwargs):
        raise RuntimeError("curl falló (7): connection refused")

    monkeypatch.setattr(downloader, "_curl_download", broken)

    downloader.download(source.as_uri(), dest)

    assert dest.read_bytes() == b"from urllib"


def test_download_uses_curl_when_it_is_present(monkeypatch, tmp_path, http_server):
    url = http_server.serve(b"via curl")
    dest = tmp_path / "out.bin"
    calls: list[str] = []

    monkeypatch.setattr(downloader, "_curl_binary", lambda: "curl")

    def fake_curl(url: str, dest: Path, curl: str | None = None) -> None:
        calls.append(curl or "")
        dest.write_bytes(b"via curl")

    monkeypatch.setattr(downloader, "_curl_download", fake_curl)

    downloader.download(url, dest)

    assert calls == ["curl"]
    assert dest.read_bytes() == b"via curl"


def test_curl_binary_is_none_without_a_working_curl(monkeypatch):
    downloader._curl_binary.cache_clear()
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("curl")))
    try:
        assert downloader._curl_binary() is None
    finally:
        downloader._curl_binary.cache_clear()


def test_curl_binary_is_none_when_the_command_fails(monkeypatch):
    downloader._curl_binary.cache_clear()
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 127))
    try:
        assert downloader._curl_binary() is None
    finally:
        downloader._curl_binary.cache_clear()


def test_run_curl_adds_resume_only_when_asked(monkeypatch, tmp_path):
    captured: list[list[str]] = []

    def fake_run(command, **kwargs):
        captured.append(list(command))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)

    downloader._run_curl("https://example.invalid/x", tmp_path / "x", resume=False, curl="curl.exe")
    downloader._run_curl("https://example.invalid/x", tmp_path / "x", resume=True, curl="curl.exe")

    assert "-C" not in captured[0]
    assert captured[1][captured[1].index("-C") + 1] == "-"
    assert captured[0][0] == "curl.exe"


def test_curl_download_retries_without_resume_after_http_416(monkeypatch, tmp_path):
    dest = tmp_path / "out.bin"
    dest.write_bytes(b"partial")
    codes = iter([33, 0])
    commands: list[list[str]] = []

    def fake_run(command, **kwargs):
        commands.append(list(command))
        return subprocess.CompletedProcess(command, next(codes))

    monkeypatch.setattr(subprocess, "run", fake_run)

    downloader._curl_download("https://example.invalid/x", dest, "curl")

    assert len(commands) == 2
    assert "-C" in commands[0]
    assert "-C" not in commands[1]


def test_curl_download_raises_with_the_exit_code(monkeypatch, tmp_path):
    monkeypatch.setattr(
        subprocess, "run", lambda command, **kwargs: subprocess.CompletedProcess(command, 7, stderr="refused")
    )

    with pytest.raises(RuntimeError, match="curl falló"):
        downloader._curl_download("https://example.invalid/x", tmp_path / "x", "curl")
