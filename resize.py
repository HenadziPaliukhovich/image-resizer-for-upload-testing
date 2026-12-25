#!/usr/bin/env python3
"""Image Resizer for Upload Testing.

Usage:
    python resize.py <image_or_folder> [...] [--sizes WxH,WxH]
        [--format jpg|png|webp] [--output DIR]

Generates cover-cropped output images per source file (4 by default), next to it.
"""

import argparse
import os
import re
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

MAX_SIDE = 8000

JPEG_QUALITY = 95

# Files picked up when a folder is given
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff"}

# Colour space named in the ICC profile header for each image mode
ICC_COLOR_SPACES = {
    "L": b"GRAY",
    "LA": b"GRAY",
    "RGB": b"RGB ",
    "RGBA": b"RGB ",
    "CMYK": b"CMYK",
}


def prepare_image(img: Image.Image, output_format: str | None) -> Image.Image:
    """Apply EXIF orientation and convert to a mode that resizes and saves cleanly."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("1", "L", "P", "RGB") and "transparency" in img.info:
        img = img.convert("RGBA")
    elif img.mode == "P":
        img = img.convert("RGB")
    elif img.mode in ("CMYK", "YCbCr") and output_format in ("PNG", "WEBP"):
        img = img.convert("RGB")
    elif img.mode in ("I", "I;16") and output_format in ("JPEG", "WEBP"):
        # 16-bit greyscale PNG: scale down, a plain convert() turns it white
        img = img.point(lambda value: value / 256).convert("L")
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
    img = img.resize((new_w, new_h), Image.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return img.crop((left, top, left + target_w, top + target_h))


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


def process_image(
    input_path: Path,
    output_dir: Path,
    sizes: list[tuple[int, int]],
    convert_to: str | None = None,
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
    if output_format in ("JPEG", "PNG", "WEBP"):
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

    return success


def parse_sizes(value: str) -> list[tuple[int, int]]:
    """Parse "1920x1080,500x500" into a list of sizes without duplicates."""
    sizes = []
    for item in value.split(","):
        match = re.fullmatch(r"([0-9]{1,9})x([0-9]{1,9})", item.strip().lower())
        if not match:
            raise argparse.ArgumentTypeError(
                f"invalid size '{item}', expected WIDTHxHEIGHT, e.g. 1920x1080"
            )
        size = (int(match[1]), int(match[2]))
        if min(size) < 1 or max(size) > MAX_SIDE:
            raise argparse.ArgumentTypeError(
                f"invalid size '{item}', each side must be from 1 to {MAX_SIDE}"
            )
        if size not in sizes:
            sizes.append(size)
    return sizes


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Resize images to exact dimensions for upload testing.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "inputs", nargs="+", type=Path, metavar="image_or_folder",
        help="image file, or folder with images (subfolders are skipped)",
    )
    parser.add_argument(
        "--sizes", type=parse_sizes, default=TARGET_SIZES, metavar="WxH,WxH",
        help="comma-separated output sizes "
        "(default: 1920x1080,1280x720,800x600,400x300)",
    )
    parser.add_argument(
        "--format", choices=["jpg", "png", "webp"],
        help="convert outputs to this format (default: same as the source)",
    )
    parser.add_argument(
        "--output", type=Path, metavar="DIR",
        help="create the <name>_resized folders in DIR instead of next to the source",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    images = []
    failed = []
    for path in args.inputs:
        if not os.path.isdir(path):
            images.append(path)
            continue
        try:
            found = find_images(path)
        except OSError as e:
            print(f"ERROR: Cannot read folder {path} — {e}", file=sys.stderr)
            failed.append(path)
            continue
        if not found:
            print(f"ERROR: No images found in folder: {path}", file=sys.stderr)
            failed.append(path)
        images.extend(found)

    # The same file can be given twice, e.g. by name and inside a folder
    images = list({os.path.abspath(path): path for path in images}.values())

    used_dirs = set()
    for index, path in enumerate(images):
        if index > 0:
            print()
        output_dir = pick_output_dir(path, args.output, used_dirs)
        if not process_image(path, output_dir, args.sizes, args.format):
            failed.append(path)

    if failed:
        if len(images) > 1:
            names = ", ".join(str(path) for path in failed)
            print(f"ERROR: Failed inputs: {names}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
