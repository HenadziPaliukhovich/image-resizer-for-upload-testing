#!/usr/bin/env python3
"""Image Resizer for Upload Testing.

Usage:
    python resize.py <image_path>

Generates 4 cover-cropped output images next to the source file.
"""

import sys
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:
    print("ERROR: Pillow is not installed. Run: pip install Pillow", file=sys.stderr)
    sys.exit(1)

TARGET_SIZES = [
    (1920, 1080),
    (1280, 720),
    (800, 600),
    (400, 300),
]

JPEG_QUALITY = 95

# Colour space named in the ICC profile header for each image mode
ICC_COLOR_SPACES = {
    "L": b"GRAY",
    "LA": b"GRAY",
    "RGB": b"RGB ",
    "RGBA": b"RGB ",
    "CMYK": b"CMYK",
}


def prepare_image(img: Image.Image, is_jpeg: bool) -> Image.Image:
    """Apply EXIF orientation and convert to a mode that resizes and saves cleanly."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("1", "L", "P", "RGB") and "transparency" in img.info:
        img = img.convert("RGBA")
    elif img.mode == "P":
        img = img.convert("RGB")
    if is_jpeg and img.mode in ("LA", "RGBA"):
        # JPEG has no alpha channel: flatten on white
        img = img.convert("RGBA")
        background = Image.new("RGBA", img.size, "white")
        img = Image.alpha_composite(background, img).convert("RGB")
    return img


def matching_icc_profile(icc_profile: bytes | None, mode: str) -> bytes | None:
    """Return the profile unless it describes another colour space than the image."""
    if icc_profile and icc_profile[16:20] == ICC_COLOR_SPACES.get(mode):
        return icc_profile
    return None


def cover_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Resize image to cover target dimensions and crop from center."""
    src_w, src_h = img.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w = round(src_w * scale)
    new_h = round(src_h * scale)
    img = img.resize((new_w, new_h), Image.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return img.crop((left, top, left + target_w, top + target_h))


def main():
    if len(sys.argv) != 2:
        print("Usage: python resize.py <image_path>", file=sys.stderr)
        sys.exit(1)

    input_path = Path(sys.argv[1])

    if not input_path.exists():
        print(f"ERROR: Path does not exist: {input_path}", file=sys.stderr)
        sys.exit(1)

    if input_path.is_dir():
        print(f"ERROR: Path is a directory, not a file: {input_path}", file=sys.stderr)
        sys.exit(1)

    ext = input_path.suffix
    is_jpeg = Image.registered_extensions().get(ext.lower()) == "JPEG"

    try:
        img = Image.open(input_path)
        img.verify()
        img = Image.open(input_path)  # reopen after verify
        icc_profile = img.info.get("icc_profile")
        img = prepare_image(img, is_jpeg)
    except Exception as e:
        print(f"ERROR: Unsupported or invalid image format — {e}", file=sys.stderr)
        sys.exit(1)

    src_w, src_h = img.size
    stem = input_path.stem
    output_dir = input_path.parent / f"{stem}_resized"

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"ERROR: Cannot create output folder {output_dir} — {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Source: {input_path.resolve()} ({src_w}x{src_h})")
    print(f"Output folder: {output_dir.resolve()}")
    print()

    save_options = {}
    if is_jpeg:
        save_options["quality"] = JPEG_QUALITY
        save_options["icc_profile"] = matching_icc_profile(icc_profile, img.mode)
    success = True
    for target_w, target_h in TARGET_SIZES:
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

    if not success:
        sys.exit(1)


if __name__ == "__main__":
    main()
