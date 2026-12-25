"""TC-O: Several inputs and command line options."""

import subprocess
import sys
from pathlib import Path
from PIL import Image
import pytest

from tests.conftest import RESIZE_SCRIPT, make_image


def run(*args):
    return subprocess.run(
        [sys.executable, RESIZE_SCRIPT, *map(str, args)],
        capture_output=True,
        text=True,
    )


def names(folder: Path) -> set[str]:
    return {path.name for path in folder.iterdir()}


# TC-O-01 — several files in one run
def test_several_files(tmp_path):
    a = make_image(tmp_path / "a.jpg", 800, 600)
    b = make_image(tmp_path / "b.png", 800, 600, fmt="PNG")
    result = run(a, b)
    assert result.returncode == 0
    assert result.stderr == ""
    assert "400x300.jpg" in names(tmp_path / "a_resized")
    assert "400x300.png" in names(tmp_path / "b_resized")


# TC-O-02 — folder: images only, no subfolders or hidden files
def test_folder_input(tmp_path):
    make_image(tmp_path / "a.jpg", 800, 600)
    make_image(tmp_path / "B.PNG", 800, 600, fmt="PNG")
    make_image(tmp_path / ".hidden.jpg", 800, 600)
    (tmp_path / "notes.txt").write_text("hello")
    (tmp_path / "sub").mkdir()
    make_image(tmp_path / "sub" / "c.jpg", 800, 600)
    result = run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("Source:") == 2
    assert (tmp_path / "a_resized").is_dir()
    assert (tmp_path / "B_resized").is_dir()


# TC-O-03 — the same file given twice is processed once
def test_duplicate_input_processed_once(tmp_path):
    src = make_image(tmp_path / "a.jpg", 800, 600)
    result = run(src, tmp_path)
    assert result.returncode == 0
    assert result.stdout.count("Source:") == 1


# TC-O-04 — inputs with the same stem get separate folders
def test_same_stem_gets_numbered_folder(tmp_path):
    jpg = make_image(tmp_path / "photo.jpg", 800, 600)
    png = make_image(tmp_path / "Photo.png", 800, 600, fmt="PNG")
    result = run(jpg, png)
    assert result.returncode == 0
    assert len(names(tmp_path / "photo_resized")) == 4
    assert len(names(tmp_path / "Photo_2_resized")) == 4


# TC-O-05 — custom output folder
def test_output_folder_option(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = make_image(tmp_path / "a" / "photo.jpg", 800, 600)
    second = make_image(tmp_path / "b" / "photo.jpg", 800, 600)
    out = tmp_path / "new" / "out"
    result = run(first, second, "--output", out)
    assert result.returncode == 0
    assert names(out) == {"photo_resized", "photo_2_resized"}
    assert names(tmp_path / "a") == {"photo.jpg"}


# TC-O-06 — custom sizes replace the default ones
def test_custom_sizes(tmp_path):
    src = make_image(tmp_path / "photo.jpg", 800, 600)
    result = run(src, "--sizes", "500x500, 1X8000,500x500")
    assert result.returncode == 0, result.stderr
    out = tmp_path / "photo_resized"
    assert names(out) == {"500x500.jpg", "1x8000.jpg"}
    for size in [(500, 500), (1, 8000)]:
        with Image.open(out / f"{size[0]}x{size[1]}.jpg") as img:
            assert img.size == size


# TC-O-07 — invalid sizes are rejected before anything is created
@pytest.mark.parametrize(
    "sizes",
    ["", "500", "500x", "axb", "-5x5", "1.5x2", "0x100", "100x8001", "500x500,"],
)
def test_invalid_sizes(tmp_path, sizes):
    src = make_image(tmp_path / "photo.jpg", 800, 600)
    result = run(src, f"--sizes={sizes}")
    assert result.returncode == 2
    assert "invalid size" in result.stderr
    assert names(tmp_path) == {"photo.jpg"}
