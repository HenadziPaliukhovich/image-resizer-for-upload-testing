"""TC-P: Positive test cases."""

import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageCms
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


# TC-P-19 — relative path
def test_relative_path(jpg_landscape):
    result = subprocess.run(
        [sys.executable, RESIZE_SCRIPT, f"./{jpg_landscape.name}"],
        capture_output=True,
        text=True,
        cwd=jpg_landscape.parent,
    )
    assert result.returncode == 0
    assert output_dir(jpg_landscape).is_dir()


# All TC-P — exit code 0 on success
def test_exit_code_zero(jpg_landscape):
    result = run(jpg_landscape)
    assert result.returncode == 0


# TC-P-20 — EXIF orientation applied
def test_exif_orientation_applied(tmp_path):
    # Stored as landscape (red left, blue right); orientation 6 displays it
    # rotated 90° clockwise: portrait with red on top, blue at the bottom
    src = tmp_path / "phone.jpg"
    img = Image.new("RGB", (1600, 1200), "red")
    img.paste("blue", (800, 0, 1600, 1200))
    exif = Image.Exif()
    exif[0x0112] = 6
    img.save(src, exif=exif)

    result = run(src)
    assert result.returncode == 0
    assert "(1200x1600)" in result.stdout
    for w, h in TARGET_SIZES:
        with Image.open(output_dir(src) / f"{w}x{h}.jpg") as out:
            assert out.size == (w, h)
            assert out.getexif().get(0x0112, 1) == 1
            for x in (5, w - 5):
                r, _, b = out.getpixel((x, 5))
                assert r > 200 and b < 50, "top must be red"
                r, _, b = out.getpixel((x, h - 5))
                assert b > 200 and r < 50, "bottom must be blue"


# TC-P-21 — transparent image data with .jpg extension is flattened on white
@pytest.mark.parametrize("mode", ["RGBA", "LA", "P"])
def test_transparent_data_with_jpg_extension(tmp_path, mode):
    src = tmp_path / "actually_png.jpg"
    img = Image.new("RGBA", (800, 600), (0, 0, 0, 0))
    img.paste((0, 0, 0, 255), (400, 0, 800, 600))
    img.convert(mode).save(src, format="PNG")

    result = run(src)
    assert result.returncode == 0, result.stderr
    for w, h in TARGET_SIZES:
        with Image.open(output_dir(src) / f"{w}x{h}.jpg") as out:
            assert out.format == "JPEG"
            assert out.size == (w, h)
            assert min(out.convert("RGB").getpixel((5, h // 2))) > 240
            assert max(out.convert("RGB").getpixel((w - 5, h // 2))) < 15


# TC-P-22 — palette PNG is resized smoothly and keeps transparency
def test_palette_png_quality_and_transparency(tmp_path):
    src = tmp_path / "palette.png"
    img = Image.new("P", (1000, 700), 0)
    img.putpalette([0, 0, 0, 255, 0, 0, 0, 0, 255])
    img.paste(1, (300, 0, 701, 700))
    img.paste(2, (701, 0, 1000, 700))
    img.save(src, transparency=0)

    result = run(src)
    assert result.returncode == 0
    for w, h in TARGET_SIZES:
        with Image.open(output_dir(src) / f"{w}x{h}.png") as out:
            assert out.mode == "RGBA"
            assert out.getpixel((5, h // 2))[3] == 0
            assert out.getpixel((w // 2, h // 2)) == (255, 0, 0, 255)
            # Interpolated edge: colours that are not in the source palette
            row = {out.getpixel((x, h // 2)) for x in range(w // 2, w)}
            assert row - {(255, 0, 0, 255), (0, 0, 255, 255)}


# TC-P-23 — ICC profile is kept in JPEG output
def test_icc_profile_kept_in_jpeg(tmp_path):
    src = tmp_path / "profile.jpg"
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.new("RGB", (800, 600), "red").save(src, icc_profile=profile)

    result = run(src)
    assert result.returncode == 0
    for w, h in TARGET_SIZES:
        with Image.open(output_dir(src) / f"{w}x{h}.jpg") as out:
            assert out.info.get("icc_profile") == profile


# TC-P-24 — a grey profile is dropped when the image is flattened to RGB
def test_mismatched_icc_profile_dropped(tmp_path):
    src = tmp_path / "grey_png.jpg"
    profile = b"\0" * 16 + b"GRAY" + b"\0" * 108
    Image.new("LA", (800, 600)).save(src, format="PNG", icc_profile=profile)

    result = run(src)
    assert result.returncode == 0
    with Image.open(output_dir(src) / "400x300.jpg") as out:
        assert out.mode == "RGB"
        assert "icc_profile" not in out.info
