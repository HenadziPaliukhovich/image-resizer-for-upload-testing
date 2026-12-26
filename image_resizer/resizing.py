"""Resizing images to exact dimensions and file sizes."""

import io
import os
import sys
from pathlib import Path

from PIL import Image, ImageOps

from image_resizer.padding import PADDERS, pad_image

try:
    from pillow_heif import register_heif_opener
except ImportError:
    pass  # HEIC needs the optional extra
else:
    register_heif_opener()

TARGET_SIZES = [
    (1920, 1080),
    (1280, 720),
    (800, 600),
    (400, 300),
]

JPEG_QUALITY = 95

HEIC_HINT = (
    "HEIC needs one more package: pip install pillow-heif "
    "(with pipx: pipx inject image-resizer-for-upload-testing pillow-heif)"
)

# Files picked up when a folder is given
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff",
    ".avif", ".heic", ".heif",
}

# Colour space named in the ICC profile header for each image mode
ICC_COLOR_SPACES = {
    "L": b"GRAY",
    "LA": b"GRAY",
    "RGB": b"RGB ",
    "RGBA": b"RGB ",
    "CMYK": b"CMYK",
}

RGB_ONLY = ("PNG", "WEBP", "AVIF", "HEIF")  # no CMYK
EIGHT_BIT_ONLY = ("JPEG", "WEBP", "AVIF", "HEIF")


def prepare_image(img: Image.Image, output_format: str | None) -> Image.Image:
    """Apply EXIF orientation and convert to a mode that resizes and saves cleanly."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("1", "L", "P", "RGB") and "transparency" in img.info:
        img = img.convert("RGBA")
    elif img.mode == "P":
        img = img.convert("RGB")
    elif img.mode in ("CMYK", "YCbCr") and output_format in RGB_ONLY:
        img = img.convert("RGB")
    elif img.mode in ("I", "I;16", "I;16B") and output_format in EIGHT_BIT_ONLY:
        # 16-bit greyscale PNG or TIFF: scale down, a plain convert() turns it white
        img = img.convert("I").point(lambda value: value / 256).convert("L")
    if output_format == "JPEG" and img.mode in ("LA", "RGBA"):
        # JPEG has no alpha channel: flatten on white
        img = img.convert("RGBA")
        background = Image.new("RGBA", img.size, "white")
        img = Image.alpha_composite(background, img).convert("RGB")
    return img


def matching_icc_profile(icc_profile: bytes | None, mode: str) -> bytes | None:
    """Return the profile unless it describes another colour space than the image."""
    if icc_profile and mode in ICC_COLOR_SPACES:
        if icc_profile[16:20] != ICC_COLOR_SPACES[mode]:
            return None
    return icc_profile


def cover_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Resize image to cover target dimensions and crop from center."""
    src_w, src_h = img.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w = round(src_w * scale)
    new_h = round(src_h * scale)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    # Only the visible part is resized: a very long image would not fit into memory
    box = (
        left * src_w / new_w,
        top * src_h / new_h,
        min((left + target_w) * src_w / new_w, src_w),
        min((top + target_h) * src_h / new_h, src_h),
    )
    return img.resize((target_w, target_h), Image.LANCZOS, box=box)


def find_images(folder: Path) -> list[Path]:
    """Return images directly inside the folder, without subfolders and hidden files."""
    return sorted(
        path
        for path in folder.iterdir()
        if path.suffix.lower() in IMAGE_EXTENSIONS
        and not path.name.startswith(".")
        and path.is_file()
    )


def pick_output_dir(input_path: Path, output_root: Path | None, used: set[str]) -> Path:
    """Return <stem>_resized, numbered if another input of this run already has it."""
    root = output_root or input_path.parent
    name = f"{input_path.stem}_resized"
    number = 1
    while True:
        output_dir = root / name
        # casefold: Photo and photo are the same folder on macOS
        key = os.path.abspath(output_dir).casefold()
        if key not in used:
            used.add(key)
            return output_dir
        number += 1
        name = f"{input_path.stem}_{number}_resized"


def save_limit_images(
    img: Image.Image,
    output_dir: Path,
    ext: str,
    output_format: str | None,
    save_options: dict,
    file_size: tuple[str, int],
) -> bool:
    """Save copies just under, exactly at and just over the file size."""
    label, limit = file_size
    if output_format not in PADDERS:
        print(
            f"[FAIL] {label} — --file-size supports only JPG, PNG, GIF and WebP output "
            "(and AVIF, HEIC)",
            file=sys.stderr,
        )
        return False

    step = 1
    if output_format == "WEBP":
        step = 2  # WebP files always have an even size
        # Metadata switches WebP to the extended layout, which allows extra chunks
        save_options = {**save_options, "exif": Image.Exif()}

    sizes = {"under": limit - step, "exact": limit, "over": limit + step}
    for name, expected in sizes.items():
        out_name = f"{label}_{name}{ext}"
        out_path = output_dir / out_name
        try:
            buffer = io.BytesIO()
            img.save(buffer, output_format, **save_options)
            out_path.write_bytes(pad_image(buffer.getvalue(), output_format, expected))
            # Verify saved file
            actual = out_path.stat().st_size
            if actual != expected:
                raise ValueError(f"expected {expected} bytes, got {actual}")
            with Image.open(out_path) as saved:
                saved.load()
                actual_w, actual_h = saved.size
            if (actual_w, actual_h) != img.size:
                raise ValueError(
                    f"expected {img.width}x{img.height}, got {actual_w}x{actual_h}"
                )
            print(f"[OK] {out_name} — verified {actual_w}x{actual_h}, {actual} bytes")
        except Exception as e:
            print(f"[FAIL] {out_name} — {e}", file=sys.stderr)
            return False
    return True


def process_image(
    input_path: Path,
    output_dir: Path,
    sizes: list[tuple[int, int]],
    convert_to: str | None = None,
    file_size: tuple[str, int] | None = None,
) -> bool:
    """Create all outputs for one image. Return False if anything failed."""
    if not os.path.exists(input_path):
        print(f"ERROR: Path does not exist: {input_path}", file=sys.stderr)
        return False

    ext = f".{convert_to}" if convert_to else input_path.suffix
    output_format = Image.registered_extensions().get(ext.lower())

    try:
        img = Image.open(input_path)
        img.verify()
        img = Image.open(input_path)  # reopen after verify
        icc_profile = img.info.get("icc_profile")
        img = prepare_image(img, output_format)
    except Exception as e:
        print(f"ERROR: Unsupported or invalid image format — {e}", file=sys.stderr)
        if input_path.suffix.lower() in (".heic", ".heif") and "HEIF" not in Image.OPEN:
            print(HEIC_HINT, file=sys.stderr)
        return False

    src_w, src_h = img.size

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"ERROR: Cannot create output folder {output_dir} — {e}", file=sys.stderr)
        return False

    print(f"Source: {input_path.resolve()} ({src_w}x{src_h})")
    print(f"Output folder: {output_dir.resolve()}")
    print()

    save_options = {}
    if output_format == "JPEG":
        save_options["quality"] = JPEG_QUALITY
    if output_format in ("JPEG", "PNG", "WEBP", "AVIF"):
        save_options["icc_profile"] = matching_icc_profile(icc_profile, img.mode)
    success = True
    for target_w, target_h in sizes:
        out_name = f"{target_w}x{target_h}{ext}"
        out_path = output_dir / out_name
        try:
            result = cover_crop(img.copy(), target_w, target_h)
            result.save(out_path, **save_options)
            # Verify saved file
            with Image.open(out_path) as saved:
                actual_w, actual_h = saved.size
            if (actual_w, actual_h) != (target_w, target_h):
                raise ValueError(
                    f"expected {target_w}x{target_h}, got {actual_w}x{actual_h}"
                )
            print(f"[OK] {out_name} — verified {actual_w}x{actual_h}")
        except Exception as e:
            print(f"[FAIL] {out_name} — {e}", file=sys.stderr)
            success = False

    if file_size:
        # The smallest image leaves the most room for padding
        target_w, target_h = min(sizes, key=lambda size: size[0] * size[1])
        result = cover_crop(img, target_w, target_h)
        if not save_limit_images(
            result, output_dir, ext, output_format, save_options, file_size
        ):
            success = False

    return success
