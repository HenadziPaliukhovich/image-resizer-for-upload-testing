"""TC-N: Negative test cases."""

import subprocess
import sys
from pathlib import Path
from PIL import Image
import pytest

from image_resizer import cli, resizing
from tests.conftest import RESIZE_SCRIPT, make_image


def run(*args):
    return subprocess.run(
        [sys.executable, RESIZE_SCRIPT, *args],
        capture_output=True,
        text=True,
    )


# TC-N-01
def test_nonexistent_path():
    result = run("/no/such/file.jpg")
    assert result.returncode == 1
    assert "does not exist" in result.stderr.lower()


# TC-N-02
def test_folder_without_images(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    result = run(str(tmp_path))
    assert result.returncode == 1
    assert "no images found in folder" in result.stderr.lower()


# TC-N-03
def test_unsupported_txt(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("hello")
    result = run(str(f))
    assert result.returncode == 1
    assert "unsupported" in result.stderr.lower() or "invalid" in result.stderr.lower()


# TC-N-04
def test_unsupported_pdf(tmp_path):
    f = tmp_path / "doc.pdf"
    f.write_bytes(b"%PDF-1.4 fake content")
    result = run(str(f))
    assert result.returncode == 1


# TC-N-05
def test_corrupted_image(tmp_path):
    f = tmp_path / "broken.jpg"
    f.write_bytes(b"\xff\xd8\xff this is not a real jpeg")
    result = run(str(f))
    assert result.returncode == 1
    assert "error" in result.stderr.lower()


# TC-N-06
def test_zero_byte_file(tmp_path):
    f = tmp_path / "empty.jpg"
    f.write_bytes(b"")
    result = run(str(f))
    assert result.returncode == 1


# TC-N-07
def test_no_arguments():
    result = run()
    assert result.returncode == 2
    assert "usage" in result.stderr.lower()


# TC-N-08 — one broken file does not stop the others
def test_failed_file_does_not_stop_others(tmp_path):
    first = make_image(tmp_path / "a.jpg", 800, 600)
    broken = tmp_path / "b.jpg"
    broken.write_bytes(b"x")
    missing = tmp_path / "missing.jpg"
    last = make_image(tmp_path / "c.jpg", 800, 600)
    result = run(str(first), str(broken), str(missing), str(last))
    assert result.returncode == 1
    assert len(list((tmp_path / "a_resized").iterdir())) == 4
    assert len(list((tmp_path / "c_resized").iterdir())) == 4
    assert f"Failed inputs: {broken}, {missing}\n" in result.stderr


# TC-N-09 — output folder cannot be created
def test_output_folder_cannot_be_created(tmp_path):
    src = make_image(tmp_path / "photo.jpg", 800, 600)
    (tmp_path / "photo_resized").write_text("a file blocks the folder name")
    result = run(str(src))
    assert result.returncode == 1
    assert "cannot create output folder" in result.stderr.lower()


# TC-N-10 — errors go to stderr, not stdout
def test_errors_go_to_stderr():
    result = run("/no/such/file.jpg")
    assert result.returncode == 1
    assert "error" in result.stderr.lower()
    assert result.stdout == ""


# TC-N-11 — saved size differs from target
def test_size_mismatch_fails(tmp_path, monkeypatch, capsys):
    src = make_image(tmp_path / "photo.jpg", 800, 600)
    monkeypatch.setattr(sys, "argv", ["resize.py", str(src)])
    monkeypatch.setattr(
        resizing, "cover_crop", lambda img, w, h: Image.new("RGB", (w - 1, h))
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "[OK]" not in captured.out
    assert "[FAIL] 1920x1080.jpg — expected 1920x1080, got 1919x1080" in captured.err
