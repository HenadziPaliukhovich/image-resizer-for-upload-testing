"""Shared fixtures for image resizer tests."""

import pytest
from pathlib import Path
from PIL import Image
import tempfile
import shutil


@pytest.fixture
def tmp_dir():
    """Temporary directory cleaned up after each test."""
    d = tempfile.mkdtemp()
    yield Path(d)
    shutil.rmtree(d, ignore_errors=True)


def make_image(path: Path, width: int, height: int, fmt: str = "JPEG") -> Path:
    """Create a solid-color test image at given path."""
    img = Image.new("RGB", (width, height), color=(100, 149, 237))
    img.save(path, format=fmt)
    return path


@pytest.fixture
def jpg_landscape(tmp_dir):
    return make_image(tmp_dir / "photo.jpg", 3840, 2160)


@pytest.fixture
def jpg_portrait(tmp_dir):
    return make_image(tmp_dir / "portrait.jpg", 1080, 1920)


@pytest.fixture
def jpg_square(tmp_dir):
    return make_image(tmp_dir / "square.jpg", 2000, 2000)


@pytest.fixture
def jpg_tiny(tmp_dir):
    return make_image(tmp_dir / "tiny.jpg", 320, 240)


@pytest.fixture
def jpg_panorama(tmp_dir):
    return make_image(tmp_dir / "panorama.jpg", 8000, 1000)


@pytest.fixture
def jpg_tall(tmp_dir):
    return make_image(tmp_dir / "tall.jpg", 600, 8000)


@pytest.fixture
def png_landscape(tmp_dir):
    return make_image(tmp_dir / "image.png", 1920, 1200, fmt="PNG")


@pytest.fixture
def jpg_exact_1920(tmp_dir):
    return make_image(tmp_dir / "1920x1080.jpg", 1920, 1080)


RESIZE_SCRIPT = str(Path(__file__).resolve().parent.parent / "resize.py")
TARGET_SIZES = [(1920, 1080), (1280, 720), (800, 600), (400, 300)]
