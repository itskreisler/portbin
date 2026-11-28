from __future__ import annotations

import gzip
import io
import tarfile
import zipfile

import pytest

from portbin import extractor


def test_extract_zip_flattens_a_single_root_with_bin(make_zip, tmp_path):
    archive = make_zip({"demo-1.2.3/bin/demo": "#!/bin/sh\n", "demo-1.2.3/README": "hi\n"})
    dest = tmp_path / "out"

    extractor.extract(archive, dest)

    assert (dest / "bin" / "demo").read_text() == "#!/bin/sh\n"
    assert (dest / "README").read_text() == "hi\n"
    assert not (dest / "demo-1.2.3").exists()


def test_extract_zip_keeps_several_roots(make_zip, tmp_path):
    archive = make_zip({"a.txt": "a", "b.txt": "b"})
    dest = tmp_path / "out"

    extractor.extract(archive, dest)

    assert sorted(p.name for p in dest.iterdir()) == ["a.txt", "b.txt"]


def test_extract_tar_gz(tool_payload, make_tar, tmp_path):
    archive = make_tar(tool_payload)
    dest = tmp_path / "out"

    extractor.extract(archive, dest)

    assert (dest / "bin" / "demo").exists()


def test_extract_tar_xz(tool_payload, tmp_path):
    archive = tmp_path / "demo.tar.xz"
    with tarfile.open(archive, "w:xz") as tf:
        tf.add(tool_payload, arcname="demo-1.2.3")
    dest = tmp_path / "out"

    extractor.extract(archive, dest)

    assert (dest / "bin" / "demo").exists()


def test_extract_plain_gz_single_file(tmp_path):
    archive = tmp_path / "tool.exe.gz"
    with gzip.open(archive, "wb") as fh:
        fh.write(b"binary")
    dest = tmp_path / "out"

    extractor.extract(archive, dest)

    assert (dest / "tool.exe").read_bytes() == b"binary"


def test_extract_rejects_an_unsupported_archive(tmp_path):
    archive = tmp_path / "file.rar"
    archive.write_bytes(b"rar")

    with pytest.raises(ValueError, match="no soportado"):
        extractor.extract(archive, tmp_path / "out")


def test_extract_refuses_a_tar_member_that_escapes_the_destination(tmp_path):
    archive = tmp_path / "evil.tar"
    with tarfile.open(archive, "w") as tf:
        info = tarfile.TarInfo("../escaped.txt")
        payload = b"pwned"
        info.size = len(payload)
        tf.addfile(info, io.BytesIO(payload))
    dest = tmp_path / "out"

    with pytest.raises(tarfile.TarError):
        extractor.extract(archive, dest)

    assert not (tmp_path / "escaped.txt").exists()


def test_zip_members_cannot_escape_the_destination(make_zip, tmp_path):
    archive = make_zip({"../escaped.txt": "pwned"})
    dest = tmp_path / "out"

    extractor.extract(archive, dest)

    assert not (tmp_path / "escaped.txt").exists()


def test_reject_escaping_members_flags_a_symlink_out_of_tree(tmp_path):
    archive = tmp_path / "link.tar"
    with tarfile.open(archive, "w") as tf:
        info = tarfile.TarInfo("link")
        info.type = tarfile.SYMTYPE
        info.linkname = "../../etc/passwd"
        tf.addfile(info)

    with tarfile.open(archive) as tf:
        with pytest.raises(ValueError, match="fuera del destino"):
            extractor._reject_escaping_members(tf, tmp_path / "out")


def test_reject_escaping_members_accepts_a_clean_archive(tool_payload, make_tar, tmp_path):
    archive = make_tar(tool_payload)

    with tarfile.open(archive) as tf:
        extractor._reject_escaping_members(tf, tmp_path / "out")


@pytest.mark.parametrize("head", [b"7z\xbc\xaf'\x1c", b"MZ\x90\x00"])
def test_is_7z_recognises_both_magics(tmp_path, head):
    archive = tmp_path / "payload.bin"
    archive.write_bytes(head + b"\x00" * 10)

    assert extractor.is_7z(archive)


def test_is_7z_is_false_for_other_files(tmp_path):
    archive = tmp_path / "payload.bin"
    archive.write_bytes(b"PK\x03\x04")

    assert not extractor.is_7z(archive)


def test_is_7z_is_false_for_a_missing_file(tmp_path):
    assert not extractor.is_7z(tmp_path / "missing.bin")


def test_list_contents_works_for_zip_and_tar(make_zip, tool_payload, make_tar):
    zipped = make_zip({"a.txt": "a"})
    tarred = make_tar(tool_payload)

    assert extractor.list_contents(zipped) == ["a.txt"]
    assert "demo-1.2.3/bin/demo" in extractor.list_contents(tarred)


def test_list_contents_rejects_an_unknown_format(tmp_path):
    archive = tmp_path / "file.rar"
    archive.write_bytes(b"rar")

    with pytest.raises(ValueError, match="no soportado"):
        extractor.list_contents(archive)


def test_move_replaces_an_existing_directory(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "new.txt").write_text("new")
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "old.txt").write_text("old")

    extractor.move(source, dest)

    assert (dest / "new.txt").read_text() == "new"
    assert not (dest / "old.txt").exists()


def test_move_replaces_an_existing_file(tmp_path):
    source = tmp_path / "source.bin"
    source.write_text("new")
    dest = tmp_path / "dest.bin"
    dest.write_text("old")

    extractor.move(source, dest)

    assert dest.read_text() == "new"


def test_flatten_lifts_a_root_without_bin(tmp_path):
    """The schema documents a single inner directory being flattened; requiring
    bin/ left ffmpeg-7.x-amd64-static/ nested and every shim dangling."""
    dest = tmp_path / "out"
    inner = dest / "demo-7.0.2-amd64-static"
    inner.mkdir(parents=True)
    (inner / "ffmpeg").write_text("x")
    (inner / "notes.txt").write_text("y")

    extractor._flatten(dest)

    assert (dest / "ffmpeg").read_text() == "x"
    assert (dest / "notes.txt").read_text() == "y"
    assert not inner.exists()


def test_flatten_ignores_several_roots(tmp_path):
    dest = tmp_path / "out"
    (dest / "one").mkdir(parents=True)
    (dest / "two").mkdir()

    extractor._flatten(dest)

    assert {p.name for p in dest.iterdir()} == {"one", "two"}


def test_zipfile_still_reads_what_we_wrote(make_zip):
    archive = make_zip({"x/y.txt": "y"})

    with zipfile.ZipFile(archive) as zf:
        assert zf.namelist() == ["x/y.txt"]
