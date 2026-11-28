from __future__ import annotations

import bz2
import gzip
import io
import lzma
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

try:
    import py7zr
except ImportError:  # pragma: no cover
    py7zr = None

_ARCHIVE_MAGIC = b"7z\xbc\xaf'\x1c"


def extract(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(dest)
    elif archive.suffix in (".tar", ".tgz", ".gz", ".bz2", ".xz"):
        if tarfile.is_tarfile(archive):
            with tarfile.open(archive) as tf:
                _extract_tar(tf, dest)
        else:
            _decompress_single(archive, dest)
    elif is_7z(archive):
        if py7zr is None:  # pragma: no cover
            raise RuntimeError("py7zr no está instalado; no se puede extraer 7z")
        try:
            sz, fh = _open_7z(archive)
            try:
                sz.extractall(path=dest)
            finally:
                if fh is not None:
                    fh.close()
        except Exception:
            if not _is_sfx(archive):
                raise
            _run_sfx(archive, dest)
    else:
        raise ValueError(f"tipo de archivo no soportado: {archive}")
    _flatten(dest)


def is_7z(archive: Path) -> bool:
    name = archive.name
    if name.endswith(".7z.exe") or name.endswith(".7z"):
        return True
    try:
        head = archive.open("rb").read(6)
    except OSError:
        return False
    # A 6-byte window can never equal the 4-byte ``MZ\x90\x00`` prefix the old
    # comparison used, so a real SFX executable went unrecognised.
    return head == _ARCHIVE_MAGIC or head[:2] == b"MZ"


def list_contents(archive: Path) -> list[str]:
    """Lee el contenido de un archivo comprimido sin descomprimir (zip/tar/7z/SFX)."""
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as zf:
            return zf.namelist()
    if archive.suffix in (".tar", ".tgz", ".gz", ".bz2", ".xz") and tarfile.is_tarfile(archive):
        with tarfile.open(archive) as tf:
            return tf.getnames()
    if is_7z(archive):
        if py7zr is None:  # pragma: no cover
            raise RuntimeError("py7zr no está instalado; no se puede leer 7z")
        sz, fh = _open_7z(archive)
        try:
            return sz.getnames()
        finally:
            if fh is not None:
                fh.close()
    raise ValueError(f"tipo de archivo no soportado: {archive}")


def _extract_tar(tf: tarfile.TarFile, dest: Path) -> None:
    """Extract a tar archive, refusing members that would land outside ``dest``."""
    try:
        tf.extractall(dest, filter="data")
    except TypeError:  # Python < 3.11.4 has no extraction filters
        _reject_escaping_members(tf, dest)
        tf.extractall(dest)


def _reject_escaping_members(tf: tarfile.TarFile, dest: Path) -> None:
    root = dest.resolve()
    for member in tf.getmembers():
        target = (root / member.name).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"entrada fuera del destino: {member.name}")
        if member.issym() or member.islnk():
            link = (target.parent / member.linkname).resolve()
            if not link.is_relative_to(root):
                raise ValueError(f"enlace fuera del destino: {member.name}")


def _decompress_single(archive: Path, dest: Path) -> None:
    """Decompress a plain ``.gz``/``.bz2``/``.xz`` file (not a tar) into ``dest``."""
    openers = {".gz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open}
    opener = openers.get(archive.suffix)
    if opener is None:
        raise ValueError(f"tipo de archivo no soportado: {archive}")
    output = dest / archive.name[: -len(archive.suffix)]
    with opener(archive, "rb") as source, output.open("wb") as target:
        shutil.copyfileobj(source, target)


def _open_7z(archive: Path):
    data = archive.read_bytes()
    offset = data.find(_ARCHIVE_MAGIC)
    if offset < 0:
        raise ValueError(f"archivo 7z inválido: {archive}")
    return py7zr.SevenZipFile(io.BytesIO(data[offset:])), None


def _is_sfx(archive: Path) -> bool:
    return archive.name.lower().endswith(".exe")


def _run_sfx(archive: Path, dest: Path) -> None:
    res = subprocess.run([str(archive), f"-o{dest}", "-y"], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"SFX {archive.name} falló ({res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
        )


def _flatten(dest: Path) -> None:
    """Lift the contents of a single top-level directory into ``dest``.

    The schema documents "directorio interno único se aplana", but the old
    condition also required the inner directory to hold ``bin/``: an archive
    whose root is ``ffmpeg-7.0.2-amd64-static/ffmpeg`` (John Van Sickle's static
    builds) stayed nested, so every shim pointed at a path that never existed.
    """
    children = list(dest.iterdir())
    if len(children) != 1 or not children[0].is_dir():
        return
    inner = children[0]
    for item in list(inner.iterdir()):
        shutil.move(str(item), str(dest / item.name))
    inner.rmdir()


def move(source: Path, dest: Path) -> None:
    if dest.exists():
        if dest.is_dir():
            shutil.rmtree(dest)
        else:
            dest.unlink()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(dest))
