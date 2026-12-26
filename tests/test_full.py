"""TC-X: The --full set, formats that need newer codecs, and saved profiles."""

import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageOps
import pytest

from image_resizer import resizing  # noqa: F401 (adds HEIC to Pillow)
from image_resizer.form_set import FormRules, content_files
from tests.conftest import RESIZE_SCRIPT, make_image
from tests.test_form import read_index, rules, upload  # noqa: F401 (fixture)

HAS_HEIC = "HEIF" in Image.SAVE


def run(*args, cwd=None):
    return subprocess.run(
        [sys.executable, RESIZE_SCRIPT, *map(str, args)],
        capture_output=True, text=True, cwd=cwd,
    )


def contents(folder: Path) -> dict:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture(scope="module")
def full_set(tmp_path_factory):
    folder = tmp_path_factory.mktemp("full")
    result = run(
        "--accept", "jpg,png,webp,gif", "--min", "300x200", "--max", "4000x3000",
        "--file-size", "2MB", "--full", cwd=folder,
    )
    assert result.returncode == 0, result.stderr
    return folder / "sample_form_test"


# TC-X-01 — every file of the full set keeps to the rules it is said to keep to
def test_full_set_matches_index(full_set, upload):  # noqa: F811
    form = (("JPEG", "PNG", "WEBP", "GIF"), (300, 200), (4000, 3000), 2 * 1024 * 1024)
    assert upload(full_set, rules(*form)) == set()


# TC-X-02 — the unusual images are what their reason says
def test_unusual_images(full_set):
    def opened(name, expected="accept"):
        return Image.open(full_set / expected / name)

    assert opened("cmyk.jpg").mode == "CMYK"
    assert opened("grayscale.jpg").mode == "L"
    assert opened("progressive.jpg").info["progressive"]
    assert opened("palette.png").mode == "P"
    assert opened("transparent.png").getchannel("A").getextrema() == (0, 255)
    assert opened("transparent.webp").mode == "RGBA"
    assert opened("animated.gif", "decide").n_frames == 3
    assert opened("animated.webp", "decide").n_frames == 3
    # Bit depth and colour type in the PNG header
    assert (full_set / "accept" / "16bit.png").read_bytes()[24:26] == bytes((16, 2))
    opened("16bit.png").load()

    huge = full_set / "reject" / "huge.png"
    assert huge.stat().st_size < 20 * 1024
    assert Image.open(huge).size == (10000, 10000)

    for ext in ("jpg", "png", "webp"):
        assert opened(f"gps.{ext}").getexif().get_ifd(0x8825)[1] == "N"


def test_rotated_photo_is_upright_after_applying_exif(full_set):
    with Image.open(full_set / "accept" / "rotated.jpg") as img:
        assert img.getexif()[0x112] == 6
        upright = ImageOps.exif_transpose(img)
    with Image.open(full_set / "accept" / "640x480.jpg") as img:
        expected = img.getpixel((60, 20))  # the red corner of the sample
    assert max(abs(a - b) for a, b in zip(upright.getpixel((50, 20)), expected)) < 20


def test_difficult_names(full_set):
    names = {row["file"].partition("/")[2]: row["expected"] for row in read_index(full_set)}
    long_names = [name for name in names if len(name) == 200]
    assert len(long_names) == 1
    assert names["Bob's 100% & #1+2=3.jpg"] == "accept"
    assert names["photo.jpg.php"] == "reject"
    assert names["no_extension"] == names["photo.php.jpg"] == "decide"


# TC-X-03 — the default set is not changed by --full
def test_default_set_has_no_unusual_files(tmp_path):
    assert run("--accept", "png", cwd=tmp_path).returncode == 0
    names = {Path(row["file"]).name for row in read_index(tmp_path / "sample_form_test")}
    assert not names & {"16bit.png", "huge.png", "photo.avif", "photo.heic", "no_extension"}


# TC-X-04 — a detailed photo and a low limit
def test_full_set_with_low_limit(tmp_path, upload):  # noqa: F811
    src = tmp_path / "noise.png"
    Image.effect_noise((900, 700), 90).convert("RGB").save(src)
    result = run(src, "--accept", "png,jpg,webp,gif", "--file-size", "60KB", "--full")
    assert result.returncode == 0, result.stderr
    form = (("JPEG", "PNG", "WEBP", "GIF"), (1, 1), (10000, 10000), 60 * 1024)
    assert upload(tmp_path / "noise_form_test", rules(*form)) == set()


# TC-X-04 — the 16-bit image has no smaller version to fall back to
def test_16_bit_image_over_the_limit_is_an_error():
    img = Image.new("RGB", (2000, 2000), "blue")
    form = FormRules(["png"], file_size=("10KB", 10 * 1024), full=True)
    files = {name: make for name, _, _, make in content_files(img, form)}
    with pytest.raises(ValueError, match="more than 10240 bytes"):
        files["16bit.png"]()


# TC-X-05 — an allowed size that only one orientation fits
def test_no_rotated_photo_when_a_square_is_not_allowed(tmp_path):
    result = run(
        "--accept", "jpg", "--min", "600x100", "--max", "900x200", "--full", cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    names = {row["file"] for row in read_index(tmp_path / "sample_form_test")}
    assert "accept/gps.jpg" in names
    assert "accept/rotated.jpg" not in names


# TC-X-06 — AVIF, and HEIC with the optional package
@pytest.mark.parametrize(
    "ext,fmt",
    [
        ("avif", "AVIF"),
        pytest.param(
            "heic", "HEIF",
            marks=pytest.mark.skipif(not HAS_HEIC, reason="pillow-heif is not installed"),
        ),
    ],
)
def test_phone_formats(tmp_path, ext, fmt):
    result = run(
        "--accept", ext, "--min", "300x300", "--file-size", "300KB", "--full", cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    folder = tmp_path / "sample_form_test"
    for name, size in (
        (f"accept/300KB_exact.{ext}", (640, 480)), (f"reject/299x300.{ext}", (299, 300)),
    ):
        with Image.open(folder / name) as img:
            img.load()
            assert (img.format, img.size) == (fmt, size)
    assert (folder / f"accept/300KB_exact.{ext}").stat().st_size == 300 * 1024
    with pytest.raises(Exception):
        Image.open(folder / f"reject/truncated.{ext}").load()
    with Image.open(folder / f"accept/gps.{ext}") as img:
        assert img.getexif().get_ifd(0x8825)[1] == "N"


@pytest.mark.skipif(HAS_HEIC, reason="pillow-heif is installed")
def test_heic_without_the_package(tmp_path):
    result = run("--accept", "heic", cwd=tmp_path)
    assert result.returncode == 2
    assert "pip install pillow-heif" in result.stderr
    (tmp_path / "photo.heic").write_bytes(b"\0\0\0\x18ftypheic")
    result = run(tmp_path / "photo.heic")
    assert result.returncode == 1
    assert "pip install pillow-heif" in result.stderr


@pytest.mark.skipif(not HAS_HEIC, reason="pillow-heif is not installed")
def test_iphone_photo_as_a_source(tmp_path):
    src = make_image(tmp_path / "IMG_0001.HEIC", 1200, 900, fmt="HEIF")
    result = run(src, "--format", "jpg", "--sizes", "400x300")
    assert result.returncode == 0, result.stderr
    with Image.open(tmp_path / "IMG_0001_resized" / "400x300.jpg") as img:
        assert (img.format, img.size) == ("JPEG", (400, 300))


def test_resize_to_avif_with_a_size_limit(tmp_path):
    src = tmp_path / "print.jpg"
    Image.new("CMYK", (800, 600), (0, 200, 200, 0)).save(src)
    result = run(src, "--format", "avif", "--sizes", "400x300", "--file-size", "50KB")
    assert result.returncode == 0, result.stderr
    exact = tmp_path / "print_resized" / "50KB_exact.avif"
    assert exact.stat().st_size == 50 * 1024
    with Image.open(exact) as img:
        assert img.format == "AVIF"


# TC-X-07 — SVG
def test_svg_set(tmp_path):
    result = run(
        "--accept", "svg", "--min", "300x300", "--file-size", "50KB", "--full", cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    folder = tmp_path / "sample_form_test"
    for path in [*(folder / "accept").glob("*.svg"), folder / "reject/50KB_over.svg"]:
        assert ET.parse(path).getroot().get("width") == "640"
    assert (folder / "accept/50KB_exact.svg").stat().st_size == 50 * 1024
    with pytest.raises(ET.ParseError):
        ET.parse(folder / "reject/truncated.svg")
    script = ET.parse(folder / "decide/script.svg").getroot()
    assert [element.text for element in script if element.tag.endswith("script")] == [None]
    assert not (folder / "reject/drawing.svg").exists()


# TC-X-08 — the same rules give the same bytes, on any day
def test_profile_repeats_the_set(tmp_path):
    options = ("--accept", "gif,jpg,png", "--max", "800x800", "--file-size", "1MB", "--full")
    first = run(*options, "--save-profile", "avatar.toml", cwd=tmp_path)
    assert first.returncode == 0, first.stderr
    second = run("--profile", "avatar.toml", cwd=tmp_path)
    assert second.returncode == 0, second.stderr
    expected = contents(tmp_path / "sample_form_test")
    assert len(expected) > 60
    assert contents(tmp_path / "avatar_form_test") == expected
    saved = tomllib.loads((tmp_path / "avatar.toml").read_text(encoding="utf-8"))
    assert saved == {
        "accept": ["gif", "jpg", "png"], "max": "800x800", "file-size": "1MB", "full": True,
    }


# TC-X-09 — decisions of the team, own picture, override from the command line
def test_profile_with_decisions(tmp_path):
    make_image(tmp_path / "my photo.jpg", 700, 700)
    (tmp_path / "form.toml").write_text(
        'accept = "jpg, png"\nimage = "my photo.jpg"\nmin = "300x300"\nfull = true\n'
        '[expect]\n"png_renamed.jpg" = "reject"\n'
    )
    other = tmp_path / "other"
    other.mkdir()
    result = run("--profile", "../form.toml", "--min", "50x50", "--no-full", cwd=other)
    assert result.returncode == 0, result.stderr
    index = {row["file"] for row in read_index(other / "form_form_test")}
    assert "reject/png_renamed.jpg" in index
    assert "reject/49x50.jpg" in index
    assert not any("299" in name or "gps" in name for name in index)


# TC-X-10 — a mistake in the profile is not ignored
@pytest.mark.parametrize(
    "text,message",
    [
        ('acept = ["jpg"]', "unknown key: acept"),
        ('accept = ["jpg"]\n[upload]\nadress = "x"', "unknown [upload] key: adress"),
        ('accept = ["jpg"', "cannot read profile"),
        ('min = "300x300"', "accept is missing"),
        ('accept = ["jpg"]\nmin = "300"', "invalid size"),
        ('accept = ["jpg"]\nfull = "yes"', "true or false"),
        ('accept = ["jpg"]\nupload = 1', "must be a table"),
        ('accept = ["jpg"]\n[expect]\n"photo.png" = "maybe"', "must be accept, reject"),
    ],
)
def test_wrong_profile(tmp_path, text, message):
    (tmp_path / "form.toml").write_text(text)
    result = run("--profile", "form.toml", cwd=tmp_path)
    assert result.returncode == 2
    assert message in result.stderr
    assert "Traceback" not in result.stderr
    assert [path.name for path in tmp_path.iterdir()] == ["form.toml"]


def test_unknown_file_in_expect(tmp_path):
    (tmp_path / "form.toml").write_text('accept = ["jpg"]\n[expect]\n"foto.png" = "accept"')
    result = run("--profile", "form.toml", cwd=tmp_path)
    assert result.returncode == 1
    assert "no such files: foto.png" in result.stderr
    assert not (tmp_path / "form_form_test").exists()


def test_existing_profile_is_not_replaced(tmp_path):
    (tmp_path / "form.toml").write_text("mine")
    result = run("--accept", "jpg", "--save-profile", "form.toml", cwd=tmp_path)
    assert result.returncode == 2
    assert "already exists" in result.stderr
    assert (tmp_path / "form.toml").read_text() == "mine"


# TC-X-11 — names in other alphabets on a console that cannot show them
def test_console_without_unicode(tmp_path):
    result = subprocess.run(
        [sys.executable, RESIZE_SCRIPT, "--accept", "jpg"],
        capture_output=True, cwd=tmp_path,
        env={"PATH": "", "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"},
    )
    assert result.returncode == 0, result.stderr
    assert len(read_index(tmp_path / "sample_form_test")) == 17


def test_version():
    from image_resizer import __version__

    result = run("--version")
    assert result.stdout == f"image-resizer {__version__}\n"
