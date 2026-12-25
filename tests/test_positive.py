"""TC-P: Positive test cases."""

import subprocess
import sys
from pathlib import Path
from PIL import Image
import pytest

from tests.conftest import RESIZE_SCRIPT, TARGET_SIZES, make_image


def run(path: Path):
    """Run resize.py and return CompletedProcess."""
    result = subprocess.run(
        [sys.executable, RESIZE_SCRIPT, str(path)],
        capture_output=True,
        text=True,
    )
    return result


def output_dir(path: Path) -> Path:
    return path.parent / f"{path.stem}_resized"


# TC-P-01
def test_jpg_landscape_creates_output_folder(jpg_landscape):
    result = run(jpg_landscape)
    assert result.returncode == 0
    assert output_dir(jpg_landscape).is_dir()


# TC-P-02
def test_png_creates_output_folder(png_landscape):
    result = run(png_landscape)
    assert result.returncode == 0
    assert output_dir(png_landscape).is_dir()


# TC-P-03
def test_jpg_portrait(jpg_portrait):
    result = run(jpg_portrait)
    assert result.returncode == 0
    out = output_dir(jpg_portrait)
    for w, h in TARGET_SIZES:
        f = out / f"{w}x{h}.jpg"
        assert f.exists(), f"Missing {f.name}"
        with Image.open(f) as img:
            assert img.size == (w, h)


# TC-P-04
def test_jpg_square(jpg_square):
    result = run(jpg_square)
    assert result.returncode == 0
    out = output_dir(jpg_square)
    for w, h in TARGET_SIZES:
        with Image.open(out / f"{w}x{h}.jpg") as img:
            assert img.size == (w, h)


# TC-P-05..08 — exact dimensions for each target size
@pytest.mark.parametrize("w,h", TARGET_SIZES)
def test_exact_output_dimensions(jpg_landscape, w, h):
    run(jpg_landscape)
    out_file = output_dir(jpg_landscape) / f"{w}x{h}.jpg"
    assert out_file.exists()
    with Image.open(out_file) as img:
        assert img.size == (w, h), f"Expected {w}x{h}, got {img.size}"


# TC-P-09 — output file naming
def test_output_file_names(jpg_landscape):
    run(jpg_landscape)
    out = output_dir(jpg_landscape)
    for w, h in TARGET_SIZES:
        assert (out / f"{w}x{h}.jpg").exists()


# TC-P-10 — subfolder naming
def test_output_subfolder_name(jpg_landscape):
    run(jpg_landscape)
    assert (jpg_landscape.parent / "photo_resized").is_dir()


# TC-P-11 — subfolder created next to source
def test_output_folder_location(jpg_landscape):
    run(jpg_landscape)
    expected = jpg_landscape.parent / "photo_resized"
    assert expected.is_dir()


# TC-P-12 — PNG extension preserved
def test_png_extension_preserved(png_landscape):
    run(png_landscape)
    out = output_dir(png_landscape)
    for w, h in TARGET_SIZES:
        assert (out / f"{w}x{h}.png").exists()


# TC-P-13 — stdout contains [OK] verified lines
def test_stdout_ok_lines(jpg_landscape):
    result = run(jpg_landscape)
    for w, h in TARGET_SIZES:
        assert f"[OK] {w}x{h}.jpg" in result.stdout
        assert f"verified {w}x{h}" in result.stdout


# TC-P-14 — source info in stdout
def test_stdout_source_line(jpg_landscape):
    result = run(jpg_landscape)
    assert "Source:" in result.stdout
    assert "3840x2160" in result.stdout


# TC-P-15 — output folder path in stdout
def test_stdout_output_folder_line(jpg_landscape):
    result = run(jpg_landscape)
    assert "Output folder:" in result.stdout


# TC-P-16 — tiny source upscaled correctly
def test_tiny_source_upscaled(jpg_tiny):
    result = run(jpg_tiny)
    assert result.returncode == 0
    out = output_dir(jpg_tiny)
    for w, h in TARGET_SIZES:
        with Image.open(out / f"{w}x{h}.jpg") as img:
            assert img.size == (w, h)


# TC-P-17 — re-run overwrites existing output
def test_rerun_overwrites(jpg_landscape):
    run(jpg_landscape)
    result = run(jpg_landscape)
    assert result.returncode == 0
    out = output_dir(jpg_landscape)
    for w, h in TARGET_SIZES:
        assert (out / f"{w}x{h}.jpg").exists()


# TC-P-18 — absolute path
def test_absolute_path(jpg_landscape):
    result = run(jpg_landscape.resolve())
    assert result.returncode == 0


# TC-P-19 — exit code 0 on success
def test_exit_code_zero(jpg_landscape):
    result = run(jpg_landscape)
    assert result.returncode == 0
