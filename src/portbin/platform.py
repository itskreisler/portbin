from __future__ import annotations

import os
import platform as _pyplatform
import re
import shlex
import sys
from pathlib import Path

_WIN_VAR = re.compile(r"%([^%]+)%")


def is_windows() -> bool:
    return sys.platform == "win32"



def info() -> dict[str, str]:
    return {
        "os": _pyplatform.system(),
        "release": _pyplatform.release(),
        "version": _pyplatform.version(),
        "arch": _pyplatform.machine(),
        "python": _pyplatform.python_version(),
        "python_exe": sys.executable,
        "cwd": str(Path.cwd()),
        "home": str(Path.home()),
    }


def is_admin() -> bool:
    if is_windows():
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def expand(value: str) -> str:
    """Expand ``%VAR%`` and ``$VAR`` placeholders plus a leading ``~``.

    ``os.path.expandvars`` only knows ``%VAR%`` on Windows, so manifests written
    for Windows (``%TEMP%/portbin/x``) used to keep the literal placeholder on
    POSIX and resolved to a directory called ``%TEMP%`` in the current one.
    ``%TEMP%``, ``%TMP%`` and ``%TMPDIR%`` fall back to :func:`temp_dir` when the
    variable is not set, which keeps such manifests usable everywhere.
    """
    value = _WIN_VAR.sub(lambda match: _win_var(match.group(1)), value)
    value = os.path.expandvars(value)
    if value.startswith("~"):
        value = os.path.expanduser(value)
    return value


def _win_var(name: str) -> str:
    found = os.environ.get(name)
    if found:
        return found
    if name.upper() in ("TEMP", "TMP", "TMPDIR"):
        return str(temp_dir())
    return f"%{name}%"


def resolve_path(value: str) -> Path:
    return Path(expand(value))


def expand_command(value: str) -> str:
    """Expand placeholders in a command line, keeping its quoting intact.

    Splitting on whitespace and rejoining destroyed quoted arguments
    (``"C:\\Program Files\\x.exe"`` and ``--arg "two words"``), so this only
    expands variables now.
    """
    return expand(value)


def split_command(value: str) -> list[str]:
    """Split a command line into arguments, honouring quotes."""
    return shlex.split(expand(value), posix=not is_windows())


def default_bin_dir() -> Path:
    return Path.home() / ".local" / "bin"


def binary_name(name: str) -> str:
    """Return the executable file name for ``name`` on this platform."""
    if is_windows() and not name.lower().endswith(".exe"):
        return f"{name}.exe"
    return name


def shim_name(name: str) -> str:
    """Return the shim file name for ``name`` on this platform."""
    return f"{name}.cmd" if is_windows() else name


def shim_path(bin_dir: str | Path, name: str) -> Path:
    return Path(bin_dir) / shim_name(name)


def default_prefix() -> Path:
    return Path.home() / ".local" / "share" / "portbin" / "tools"


def translate_path(value: str, bin_dir: str | None = None, prefix: str | None = None) -> str:
    out = _norm(expand(value))
    if prefix:
        old = _norm(default_prefix())
        out = out.replace(old + "/", _norm(prefix) + "/").replace(old, _norm(prefix))
    if bin_dir:
        old = _norm(default_bin_dir())
        out = out.replace(old + "/", _norm(bin_dir) + "/").replace(old, _norm(bin_dir))
    return str(Path(out))


def translate_command(value: str, bin_dir: str | None = None, prefix: str | None = None) -> str:
    out = expand(value).replace("\\", "/")
    if prefix:
        old = _norm(default_prefix())
        out = out.replace(old + "/", _norm(prefix) + "/").replace(old, _norm(prefix))
    if bin_dir:
        old = _norm(default_bin_dir())
        out = out.replace(old + "/", _norm(bin_dir) + "/").replace(old, _norm(bin_dir))
    return out



def _norm(p: str | Path) -> str:
    return str(Path(p)).replace("\\", "/")


def temp_dir() -> Path:
    """Return the per-user temporary directory for this platform.

    POSIX honours ``TMPDIR`` first, Windows ``TEMP`` then ``TMP``; the previous
    version read ``TEMP`` on every platform, which is unset on a normal Linux
    install and made ``%TEMP%`` in a manifest resolve to the current directory.
    """
    names = ("TEMP", "TMP") if is_windows() else ("TMPDIR", "TEMP", "TMP")
    for name in names:
        found = os.environ.get(name)
        if found:
            return Path(found)
    if is_windows():
        return Path(r"C:\Windows\Temp")
    return Path("/tmp")



def temp_stage_dir() -> Path:
    return temp_dir() / "portbin"


def cleanup_temp() -> None:
    stage = temp_stage_dir()
    if stage.exists():
        import shutil

        shutil.rmtree(stage, ignore_errors=True)