"""TC-O: Several inputs and command line options."""

import io
import struct
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageCms
import pytest

from image_resizer.padding import pad_image
from tests.conftest import RESIZE_SCRIPT, TARGET_SIZES, make_image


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


# TC-O-08 — output conversion from every colour mode a source may have
@pytest.mark.parametrize("fmt,expected", [("jpg", "JPEG"), ("png", "PNG"), ("webp", "WEBP")])
@pytest.mark.parametrize(
    "name,mode",
    [("a.jpg", "RGB"), ("a.jpg", "CMYK"), ("a.jpg", "L"), ("a.png", "RGBA"),
     ("a.png", "LA"), ("a.png", "P"), ("a.gif", "P"), ("a.webp", "RGBA")],
)
def test_format_conversion(tmp_path, name, mode, fmt, expected):
    Image.new(mode, (800, 600)).save(tmp_path / name)
    result = run(tmp_path / name, "--format", fmt)
    assert result.returncode == 0, result.stderr
    out = tmp_path / "a_resized"
    assert names(out) == {f"{w}x{h}.{fmt}" for w, h in TARGET_SIZES}
    with Image.open(out / f"400x300.{fmt}") as img:
        img.load()
        assert img.format == expected
        assert img.size == (400, 300)


# TC-O-09 — conversion keeps transparency and the ICC profile
def test_conversion_keeps_transparency_and_profile(tmp_path):
    src = tmp_path / "logo.png"
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.new("RGBA", (800, 600), (0, 0, 0, 0)).save(src, icc_profile=profile)
    result = run(src, "--format", "webp")
    assert result.returncode == 0
    with Image.open(tmp_path / "logo_resized" / "400x300.webp") as img:
        assert img.convert("RGBA").getpixel((200, 150))[3] == 0
        assert img.info["icc_profile"] == profile


# TC-O-10 — 16-bit greyscale keeps its brightness in 8-bit formats
@pytest.mark.parametrize("fmt", ["jpg", "webp"])
def test_16_bit_greyscale_conversion(tmp_path, fmt):
    src = tmp_path / "scan.png"
    Image.new("I;16", (800, 600), 128 * 256).save(src)
    result = run(src, "--format", fmt)
    assert result.returncode == 0, result.stderr
    with Image.open(tmp_path / "scan_resized" / f"400x300.{fmt}") as img:
        assert abs(img.convert("L").getpixel((200, 150)) - 128) <= 2


def test_big_endian_16_bit_tiff_conversion(tmp_path):
    src = tmp_path / "scan.tif"
    # Pillow writes only little-endian: the header and 9 tags are written here
    width, height, pixels = 40, 30, (128 * 256).to_bytes(2, "big") * 1200
    tags = [(256, 3, width << 16), (257, 3, height << 16), (258, 3, 16 << 16), (259, 3, 1 << 16),
            (262, 3, 1 << 16), (273, 4, 8), (277, 3, 1 << 16), (278, 3, height << 16),
            (279, 4, len(pixels))]
    src.write_bytes(
        b"MM\0*" + (8 + len(pixels)).to_bytes(4, "big") + pixels + len(tags).to_bytes(2, "big")
        + b"".join(struct.pack(">HHII", tag, kind, 1, value) for tag, kind, value in tags)
        + bytes(4)
    )
    result = run(src, "--format", "webp", "--sizes", "20x10")
    assert result.returncode == 0, result.stderr
    with Image.open(tmp_path / "scan_resized" / "20x10.webp") as img:
        assert abs(img.convert("L").getpixel((10, 5)) - 128) <= 2


# TC-O-11 — unknown output format is rejected
def test_unknown_format(tmp_path):
    src = make_image(tmp_path / "photo.jpg", 800, 600)
    result = run(src, "--format", "heic")
    assert result.returncode == 2
    assert "invalid choice" in result.stderr
    assert names(tmp_path) == {"photo.jpg"}


# TC-O-12 — files just under, exactly at and just over the limit
@pytest.mark.parametrize("fmt,step", [("jpg", 1), ("png", 1), ("webp", 2)])
@pytest.mark.parametrize(
    "value,label,limit",
    [("5mb", "5MB", 5 * 1024 * 1024), ("500KB", "500KB", 500 * 1024),
     ("5000000", "5000000B", 5_000_000)],
)
def test_file_size(tmp_path, fmt, step, value, label, limit):
    src = make_image(tmp_path / "photo.jpg", 800, 600)
    result = run(src, "--format", fmt, "--file-size", value)
    assert result.returncode == 0, result.stderr
    out = tmp_path / "photo_resized"
    assert len(names(out)) == 4 + 3
    with Image.open(out / f"400x300.{fmt}") as img:
        pixels = img.convert("RGB").tobytes()
    for name, size in [("under", limit - step), ("exact", limit), ("over", limit + step)]:
        path = out / f"{label}_{name}.{fmt}"
        assert path.stat().st_size == size
        assert f"[OK] {path.name} — verified 400x300, {size} bytes" in result.stdout
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            assert img.size == (400, 300)
            assert img.convert("RGB").tobytes() == pixels


# TC-O-13 — padding around the segment/chunk size limits stays exact and readable
@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_padding_boundaries(fmt):
    img = Image.effect_noise((64, 48), 50).convert("RGB")
    buffer = io.BytesIO()
    options = {"exif": Image.Exif()} if fmt == "WEBP" else {}
    img.save(buffer, fmt, **options)
    data = buffer.getvalue()
    with Image.open(io.BytesIO(data)) as original:
        pixels = original.tobytes()

    step = 2 if fmt == "WEBP" else 1
    paddings = [0, *range(12, 30, step)]
    for limit in (65537, 1024 * 1024):
        start = limit - 1 if limit % 2 else limit
        paddings += range(start - 14, start + 16, step)
    for padding in paddings:
        padded = pad_image(data, fmt, len(data) + padding)
        assert len(padded) == len(data) + padding
        with Image.open(io.BytesIO(padded)) as result:
            assert result.tobytes() == pixels


# TC-O-14 — the image does not fit into the requested file size
def test_file_size_too_small(tmp_path):
    src = make_image(tmp_path / "photo.jpg", 800, 600)
    result = run(src, "--file-size", "100B")
    assert result.returncode == 1
    assert "[FAIL] 100B_under.jpg — image takes" in result.stderr
    assert result.stdout.count("[OK]") == 4


# TC-O-15 — odd limit is impossible for WebP
def test_file_size_odd_webp(tmp_path):
    src = make_image(tmp_path / "photo.jpg", 800, 600)
    result = run(src, "--format", "webp", "--file-size", "500001")
    assert result.returncode == 1
    assert "WebP files have an even size" in result.stderr


# TC-O-16 — formats without a padding method
def test_file_size_unsupported_format(tmp_path):
    src = make_image(tmp_path / "photo.bmp", 800, 600, fmt="BMP")
    result = run(src, "--file-size", "5MB")
    assert result.returncode == 1
    assert "supports only JPG, PNG, GIF and WebP" in result.stderr


# TC-O-19 — GIF sources can be padded too, around the sub-block size limit
def test_file_size_gif(tmp_path):
    src = make_image(tmp_path / "photo.gif", 800, 600, fmt="GIF")
    result = run(src, "--file-size", "300KB")
    assert result.returncode == 0, result.stderr
    out = tmp_path / "photo_resized"
    assert (out / "300KB_exact.gif").stat().st_size == 300 * 1024
    data = (out / "400x300.gif").read_bytes()
    with Image.open(io.BytesIO(data)) as original:
        pixels = original.convert("RGB").tobytes()
    for padding in [0, *range(17, 40), *range(260, 290), *range(520, 545)]:
        padded = pad_image(data, "GIF", len(data) + padding)
        assert len(padded) == len(data) + padding
        with Image.open(io.BytesIO(padded)) as img:
            assert img.n_frames == 1
            assert img.convert("RGB").tobytes() == pixels


# TC-O-20 — an option without an image uses a generated picture
def test_generated_source(tmp_path):
    result = subprocess.run(
        [sys.executable, RESIZE_SCRIPT, "--sizes", "500x500", "--format", "png"],
        capture_output=True, text=True, cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert names(tmp_path) == {"sample_resized"}
    with Image.open(tmp_path / "sample_resized" / "500x500.png") as img:
        assert img.size == (500, 500)
        assert len(img.getcolors(1 << 20)) > 10


# TC-O-17 — invalid file sizes are rejected
@pytest.mark.parametrize("value", ["", "0", "-5MB", "1.5MB", "5GB", "501MB", "MB"])
def test_invalid_file_size(tmp_path, value):
    src = make_image(tmp_path / "photo.jpg", 800, 600)
    result = run(src, f"--file-size={value}")
    assert result.returncode == 2
    assert "invalid file size" in result.stderr
    assert names(tmp_path) == {"photo.jpg"}


# TC-O-18 — all options together, on a folder
def test_all_options_together(tmp_path):
    src = tmp_path / "in"
    src.mkdir()
    make_image(src / "a.jpg", 800, 600)
    make_image(src / "b.png", 800, 600, fmt="PNG")
    out = tmp_path / "out"
    result = run(
        src, "--sizes", "500x500,64x48", "--format", "png",
        "--file-size", "100KB", "--output", out,
    )
    assert result.returncode == 0, result.stderr
    expected = {
        "500x500.png", "64x48.png",
        "100KB_under.png", "100KB_exact.png", "100KB_over.png",
    }
    assert names(out / "a_resized") == expected
    assert names(out / "b_resized") == expected
    with Image.open(out / "a_resized" / "100KB_exact.png") as img:
        assert img.size == (64, 48)


# images before and after an option
def test_images_on_both_sides_of_an_option(tmp_path):
    first = make_image(tmp_path / "a.jpg", 80, 60)
    second = make_image(tmp_path / "b.png", 80, 60, fmt="PNG")
    result = run(first, "--sizes", "50x40", second)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "a_resized" / "50x40.jpg").is_file()
    assert (tmp_path / "b_resized" / "50x40.png").is_file()
