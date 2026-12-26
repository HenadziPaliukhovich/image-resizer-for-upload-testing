"""TC-B: Boundary and edge cases."""

import subprocess
import sys
from pathlib import Path
from PIL import Image
import pytest

from image_resizer.resizing import cover_crop
from tests.conftest import RESIZE_SCRIPT, TARGET_SIZES, make_image


def run(path: Path):
    return subprocess.run(
        [sys.executable, RESIZE_SCRIPT, str(path)],
        capture_output=True,
        text=True,
    )


def output_dir(path: Path) -> Path:
    return path.parent / f"{path.stem}_resized"


# TC-B-01 — source exactly matches largest target
def test_source_exact_target_size(jpg_exact_1920):
    result = run(jpg_exact_1920)
    assert result.returncode == 0
    out = output_dir(jpg_exact_1920)
    with Image.open(out / "1920x1080.jpg") as img:
        assert img.size == (1920, 1080)


# TC-B-02 — very wide panoramic source
def test_panoramic_source(jpg_panorama):
    result = run(jpg_panorama)
    assert result.returncode == 0
    out = output_dir(jpg_panorama)
    for w, h in TARGET_SIZES:
        with Image.open(out / f"{w}x{h}.jpg") as img:
            assert img.size == (w, h)


# TC-B-03 — very tall source
def test_tall_source(jpg_tall):
    result = run(jpg_tall)
    assert result.returncode == 0
    out = output_dir(jpg_tall)
    for w, h in TARGET_SIZES:
        with Image.open(out / f"{w}x{h}.jpg") as img:
            assert img.size == (w, h)


# TC-B-04 — filename with spaces
def test_filename_with_spaces(tmp_path):
    src = tmp_path / "my photo.jpg"
    make_image(src, 1920, 1080)
    result = run(src)
    assert result.returncode == 0
    out = tmp_path / "my photo_resized"
    assert out.is_dir()
    for w, h in TARGET_SIZES:
        assert (out / f"{w}x{h}.jpg").exists()


# TC-B-05 — filename with special characters
def test_filename_special_chars(tmp_path):
    src = tmp_path / "test-image_v2.jpg"
    make_image(src, 1920, 1080)
    result = run(src)
    assert result.returncode == 0
    out = tmp_path / "test-image_v2_resized"
    assert out.is_dir()


# TC-B-06 — deeply nested path
def test_deeply_nested_path(tmp_path):
    nested = tmp_path / "a" / "b" / "c" / "d"
    nested.mkdir(parents=True)
    src = nested / "img.jpg"
    make_image(src, 1920, 1080)
    result = run(src)
    assert result.returncode == 0
    assert (nested / "img_resized").is_dir()


# TC-B-07 — animated GIF: only the first frame is resized
def test_animated_gif_first_frame_only(tmp_path):
    src = tmp_path / "anim.gif"
    red = Image.new("RGB", (400, 300), "red")
    blue = Image.new("RGB", (400, 300), "blue")
    red.save(src, save_all=True, append_images=[blue])
    result = run(src)
    assert result.returncode == 0
    for w, h in TARGET_SIZES:
        with Image.open(output_dir(src) / f"{w}x{h}.gif") as img:
            assert img.size == (w, h)
            assert getattr(img, "n_frames", 1) == 1
            assert img.convert("RGB").getpixel((w // 2, h // 2)) == (255, 0, 0)


# TC-B-08 — only the part that stays is resized, the whole would be 200x600000
@pytest.mark.parametrize("size", [(2, 6000), (6000, 2)])
def test_very_long_source(monkeypatch, size):
    source = Image.new("RGB", size, "red")
    source.paste("blue", (size[0] // 2, size[1] // 2, *size))
    largest = []

    original = Image.Image.resize

    def watched(img, size, *args, **kwargs):
        largest.append(size[0] * size[1])
        return original(img, size, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "resize", watched)
    if size[0] < size[1]:
        result, corners = cover_crop(source, 200, 100), ((10, 10), (190, 90))
    else:
        result, corners = cover_crop(source, 100, 200), ((10, 10), (90, 190))
    assert max(largest) == 200 * 100
    assert result.size in ((200, 100), (100, 200))
    assert [result.getpixel(corner) for corner in corners] == [(255, 0, 0), (0, 0, 255)]
