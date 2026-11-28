from __future__ import annotations

import ssl
import subprocess
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from urllib import error, request

from portbin import platform

try:
    from tqdm import tqdm
except ImportError:  # pragma: no cover
    tqdm = None

_URL_OPEN_TIMEOUT = 120


def download(url: str, dest: Path, progress: Callable[[bytes], None] | None = None) -> Path:
    """Download ``url`` to ``dest``, using curl when available and urllib otherwise.

    The previous version always fell through to ``curl.exe``, a name that only
    exists on Windows, so every download on Linux and macOS died with
    ``FileNotFoundError: 'curl.exe'`` before the first byte. curl is still
    preferred where it exists (Schannel TLS plus resume), and a failed curl run
    now falls back to urllib instead of ending the install.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    curl = _curl_binary()
    if curl:
        try:
            _curl_download(url, dest, curl)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            pass
        else:
            if progress:
                progress(b"")
            return dest
    _urllib_download(url, dest, progress)
    if progress:
        progress(b"")
    return dest


@lru_cache(maxsize=1)
def _curl_binary() -> str | None:
    """Return the curl executable for this platform, or ``None`` when there is none."""
    candidate = "curl.exe" if platform.is_windows() else "curl"
    try:
        result = subprocess.run([candidate, "--version"], capture_output=True, timeout=10)
    except (subprocess.TimeoutExpired, OSError):
        return None
    return candidate if result.returncode == 0 else None


def _have_curl() -> bool:
    """Whether a usable curl binary was found."""
    return _curl_binary() is not None


def _curl_download(url: str, dest: Path, curl: str | None = None) -> None:
    curl = curl or _curl_binary()
    if not curl:
        raise RuntimeError("curl no está disponible")
    res = _run_curl(url, dest, resume=dest.exists() and dest.stat().st_size > 0, curl=curl)
    if res.returncode == 33 and dest.exists():
        # HTTP 416: the partial file is already complete or longer than the resource
        dest.unlink()
        res = _run_curl(url, dest, resume=False, curl=curl)
    if res.returncode != 0:
        raise RuntimeError(f"curl falló ({res.returncode}): {res.stderr.strip() or res.stdout.strip()}")


def _run_curl(url: str, dest: Path, resume: bool, curl: str = "curl") -> subprocess.CompletedProcess:
    command = [
        curl, "-sSL", "--fail", "--location",
        "--retry", "5", "--retry-delay", "2", "--retry-all-errors",
    ]
    if resume:
        command += ["-C", "-"]
    command += ["-o", str(dest), url]
    return subprocess.run(command, capture_output=True, text=True, timeout=600)


def _urllib_download(url: str, dest: Path, progress: Callable[[bytes], None] | None) -> None:
    """Stream ``url`` into ``dest`` through urllib, refusing a truncated body."""
    req = request.Request(url, headers={"User-Agent": "portbin"})
    part = dest.with_name(dest.name + ".part")
    written = 0
    try:
        with request.urlopen(req, context=_ssl_context(), timeout=_URL_OPEN_TIMEOUT) as resp, part.open("wb") as fh:
            total = int(resp.headers.get("Content-Length") or 0)
            with _make_progress(total) as bar:
                while chunk := resp.read(64 * 1024):
                    if progress:
                        progress(chunk)
                    fh.write(chunk)
                    written += len(chunk)
                    if bar is not None:
                        bar.update(len(chunk))
        if total and written != total:
            raise RuntimeError(f"descarga incompleta: {written} de {total} bytes ({url})")
        part.replace(dest)
    except error.HTTPError as exc:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"HTTP {exc.code} al descargar {url}") from exc
    except error.URLError as exc:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"no se pudo descargar {url}: {exc.reason}") from exc
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _make_progress(total: int):
    if tqdm is None or total <= 0:
        return _null_context()
    return tqdm(
        total=total,
        unit="B",
        unit_scale=True,
        unit_divisor=1024,
        desc="Descargando",
        mininterval=0.1,
        dynamic_ncols=True,
    )


class _null_context:
    def __enter__(self):
        return None

    def __exit__(self, *exc):
        return False


def _ssl_context() -> ssl.SSLContext | None:
    try:
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        return None
