#!/usr/bin/env python3
"""Image Resizer for Upload Testing.

Usage:
    python resize.py <image_or_folder> [...] [--sizes WxH,WxH]
        [--format jpg|png|webp] [--file-size SIZE] [--output DIR]
    python resize.py [image] --accept jpg,png [--min WxH] [--max WxH]
        [--file-size SIZE] [--output DIR]

Generates cover-cropped output images per source file (4 by default), next to it.
With --file-size also creates images just under, exactly at and just over SIZE.
With --accept creates a set of files for testing one upload form: files it must
accept, files it must reject, and index.csv with the expected result for each.
Without an image, but with at least one option, a generated picture is used.
"""

import argparse
import csv
import io
import os
import re
import sys
import tempfile
import zlib
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageOps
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

SIZE_UNITS = {"B": 1, "KB": 1024, "MB": 1024 * 1024}
MAX_FILE_SIZE = 500 * 1024 * 1024
MIN_PADDING = 12  # empty PNG chunk; JPEG and WebP need less
MIN_GIF_PADDING = 17  # application extension with one byte of data

# Formats an upload form can accept, and the extensions they are uploaded with
FORM_FORMATS = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "gif": "GIF"}
OTHER_FORMATS = {"bmp": "BMP", "tiff": "TIFF", "pdf": "PDF"}
FORM_IMAGE_SIZE = (640, 480)  # used where the size in pixels is not being tested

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


def pad_jpeg(data: bytes, padding: int) -> bytes:
    """Add comment (COM) segments after the leading APPn segments."""
    pos = 2
    while data[pos] == 0xFF and 0xE0 <= data[pos + 1] <= 0xEF:
        pos += 2 + int.from_bytes(data[pos + 2:pos + 4], "big")
    segments = []
    while padding:
        size = min(padding, 65537)  # 2-byte marker + up to 65535 bytes
        if 0 < padding - size < 4:
            size -= 4  # leave room for one more complete segment
        segments.append(b"\xff\xfe" + (size - 2).to_bytes(2, "big") + bytes(size - 4))
        padding -= size
    return data[:pos] + b"".join(segments) + data[pos:]


def pad_png(data: bytes, padding: int) -> bytes:
    """Add private ancillary chunks before the final IEND chunk."""
    chunks = []
    while padding:
        size = min(padding, 1024 * 1024)  # libpng may reject chunks over 8 MB
        if 0 < padding - size < 12:
            size -= 12  # leave room for one more complete chunk
        body = b"paDd" + bytes(size - 12)
        crc = zlib.crc32(body).to_bytes(4, "big")
        chunks.append((size - 12).to_bytes(4, "big") + body + crc)
        padding -= size
    return data[:-12] + b"".join(chunks) + data[-12:]


def pad_webp(data: bytes, padding: int) -> bytes:
    """Add an unknown chunk at the end, which readers must ignore."""
    chunk = b"paDd" + (padding - 8).to_bytes(4, "little") + bytes(padding - 8)
    data += chunk
    return data[:4] + (len(data) - 8).to_bytes(4, "little") + data[8:]


def pad_gif(data: bytes, padding: int) -> bytes:
    """Add an application extension before the trailer byte."""
    blocks = []
    padding -= 15  # 14-byte extension header and the closing zero
    while padding:
        size = min(padding, 256)  # length byte + up to 255 bytes
        if padding - size == 1:
            size -= 1  # leave room for one more complete block
        blocks.append(bytes([size - 1]) + bytes(size - 1))
        padding -= size
    extension = b"\x21\xff\x0bPADDING_1.0" + b"".join(blocks) + b"\x00"
    return data[:-1] + extension + data[-1:]


PADDERS = {"JPEG": pad_jpeg, "PNG": pad_png, "WEBP": pad_webp, "GIF": pad_gif}


def pad_image(data: bytes, output_format: str, file_size: int) -> bytes:
    """Grow an encoded image to exactly file_size bytes without touching its pixels."""
    padding = file_size - len(data)
    if padding == 0:
        return data
    if padding < (MIN_GIF_PADDING if output_format == "GIF" else MIN_PADDING):
        raise ValueError(f"image takes {len(data)} bytes, cannot make it {file_size}")
    if output_format == "WEBP" and padding % 2:
        raise ValueError(f"WebP files have an even size, cannot make it {file_size}")
    return PADDERS[output_format](data, padding)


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
            f"[FAIL] {label} — --file-size supports only JPG, PNG, GIF and WebP output",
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

    if file_size:
        # The smallest image leaves the most room for padding
        target_w, target_h = min(sizes, key=lambda size: size[0] * size[1])
        result = cover_crop(img, target_w, target_h)
        if not save_limit_images(
            result, output_dir, ext, output_format, save_options, file_size
        ):
            success = False

    return success


def draw_sample(path: Path) -> Path:
    """Draw a picture that shows cropping, stretching and rotation at a glance."""
    width, height = 1600, 1200
    img = Image.new("RGB", (width, height), "#dfe7ee")
    draw = ImageDraw.Draw(img)
    colors = ["#c0392b", "#d68910", "#1e8449", "#2471a3"]
    for index, color in enumerate(colors):
        left = index * width // 4
        draw.rectangle((left, 0, left + width // 4, height // 4), fill=color)
    for x in range(0, width, 100):
        draw.line((x, 0, x, height), fill="#8396a8", width=3)
    for y in range(0, height, 100):
        draw.line((0, y, width, y), fill="#8396a8", width=3)
    draw.ellipse((500, 400, 1100, 1000), outline="#1b2631", width=20)
    draw.polygon([(800, 500), (950, 800), (650, 800)], fill="#1b2631")
    img.save(path, quality=JPEG_QUALITY)
    return path


def encode_within(img: Image.Image, output_format: str, limit: int | None) -> bytes:
    """Encode the image, giving up detail until it takes no more than limit bytes."""
    flat = Image.new("RGB", img.size, img.getpixel((0, 0)))
    if output_format in ("JPEG", "WEBP", "PDF"):
        attempts = [(img, {"quality": quality}) for quality in (JPEG_QUALITY, 75, 40)]
        attempts.append((flat, {"quality": 40}))
    else:
        attempts = [(img, {}), (img.quantize(16), {}), (flat.convert("1", dither=Image.Dither.NONE), {})]
    for attempt, options in attempts:
        if output_format == "WEBP":
            options["exif"] = Image.Exif()  # extended layout, see save_limit_images
        elif output_format == "TIFF":
            options["compression"] = "tiff_lzw"
        buffer = io.BytesIO()
        attempt.save(buffer, output_format, **options)
        if limit is None or buffer.tell() <= limit:
            return buffer.getvalue()
    raise ValueError(
        f"a {img.width}x{img.height} {output_format} image takes more than {limit} bytes"
    )


def form_files(
    img: Image.Image,
    accept: list[str],
    min_size: tuple[int, int] | None,
    max_size: tuple[int, int] | None,
    file_size: tuple[str, int] | None,
):
    """Yield (name, expected result, reason, make_bytes) for each file of the set.

    Every file to be rejected breaks exactly one rule, so a form that lets it
    through is missing that check. Call make_bytes before taking the next item.
    """
    label, limit = file_size or ("", None)
    low = min_size or (1, 1)
    high = max_size or (MAX_SIDE, MAX_SIDE)
    width, height = (
        min(max(FORM_IMAGE_SIZE[i], low[i]), high[i]) for i in (0, 1)
    )

    def picture(w, h, output_format, room=limit):
        return encode_within(cover_crop(img, w, h), output_format, room)

    def usual(output_format):
        return lambda: picture(width, height, output_format)

    for ext in accept:
        output_format = FORM_FORMATS[ext]

        sizes = [(width, height, "accept", "ordinary image")]
        if min_size:
            sizes += [
                (low[0], low[1], "accept", "smallest allowed dimensions"),
                (low[0] - 1, low[1], "reject", "width 1 px below the minimum"),
                (low[0], low[1] - 1, "reject", "height 1 px below the minimum"),
            ]
        if max_size:
            sizes += [
                (high[0], high[1], "accept", "largest allowed dimensions"),
                (high[0] + 1, high[1], "reject", "width 1 px above the maximum"),
                (high[0], high[1] + 1, "reject", "height 1 px above the maximum"),
            ]
        seen = set()
        for w, h, expected, reason in sizes:
            if min(w, h) < 1 or (w, h) in seen:
                continue
            seen.add((w, h))
            yield (
                f"{w}x{h}.{ext}", expected, reason,
                lambda w=w, h=h: picture(w, h, output_format),
            )

        if limit:
            def limited(size):
                room = size - MIN_GIF_PADDING - 1
                return pad_image(
                    picture(width, height, output_format, room), output_format, size
                )

            step = 2 if output_format == "WEBP" and limit % 2 == 0 else 1
            targets = [
                ("under", limit - step, "accept", "just under the file size limit"),
                ("exact", limit, "accept", "exactly at the file size limit"),
                ("over", limit + step, "reject", "just over the file size limit"),
            ]
            for name, size, expected, reason in targets:
                if output_format == "WEBP" and size % 2:
                    continue  # WebP files always have an even size
                yield (
                    f"{label}_{name}.{ext}", expected, reason,
                    lambda size=size: limited(size),
                )

        def truncated():
            data = picture(width, height, output_format)
            return data[:len(data) // 2]

        yield f"truncated.{ext}", "reject", "second half of the file is missing", truncated
        yield f"empty.{ext}", "reject", "zero bytes", lambda: b""
        yield f"bmp_renamed.{ext}", "reject", f"BMP image renamed to .{ext}", usual("BMP")
        yield (
            f"text_renamed.{ext}", "reject", f"text file renamed to .{ext}",
            lambda: b"This is not an image.\n",
        )

    first = accept[0]
    usual_first = usual(FORM_FORMATS[first])
    yield f"uppercase.{first.upper()}", "accept", "extension in capitals", usual_first
    if "jpg" in accept:
        yield "photo.jpeg", "accept", "the other extension of JPG", usual("JPEG")
    yield f"фото (1) é.{first}", "accept", "spaces and non-Latin letters in the name", usual_first
    yield f"{first}_renamed.txt", "reject", "image with a wrong extension", usual_first

    for ext, output_format in {**FORM_FORMATS, **OTHER_FORMATS}.items():
        if ext not in accept:
            yield f"photo.{ext}", "reject", "format is not accepted", usual(output_format)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"/>\n'
    yield "drawing.svg", "reject", "format is not accepted", svg.encode
    yield "notes.txt", "reject", "not an image", lambda: b"This is not an image.\n"

    if len(accept) > 1:
        other = accept[1]
        yield (
            f"{other}_renamed.{first}", "decide",
            f"{other} image renamed to .{first}: both are accepted, the rules do not "
            "say what happens on a mismatch",
            usual(FORM_FORMATS[other]),
        )


def create_form_files(
    input_path: Path,
    output_dir: Path,
    accept: list[str],
    min_size: tuple[int, int] | None,
    max_size: tuple[int, int] | None,
    file_size: tuple[str, int] | None,
) -> bool:
    """Create the files for testing one upload form and their index."""
    try:
        with Image.open(input_path) as source:
            img = prepare_image(source, "JPEG").convert("RGB")
    except Exception as e:
        print(f"ERROR: Cannot read image {input_path} — {e}", file=sys.stderr)
        return False

    try:
        if output_dir.exists() and any(output_dir.iterdir()):
            # The index may already hold the tester's notes
            print(
                f"ERROR: Folder already has files: {output_dir} — remove it or use --output",
                file=sys.stderr,
            )
            return False
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"ERROR: Cannot create output folder {output_dir} — {e}", file=sys.stderr)
        return False
    print(f"Output folder: {output_dir.resolve()}")
    print()

    rows = []
    success = True
    for name, expected, reason, make_bytes in form_files(
        img, accept, min_size, max_size, file_size
    ):
        out_path = output_dir / expected / name
        try:
            data = make_bytes()
            out_path.parent.mkdir(exist_ok=True)
            out_path.write_bytes(data)
        except Exception as e:
            print(f"[FAIL] {expected}/{name} — {e}", file=sys.stderr)
            success = False
            continue
        rows.append((f"{expected}/{name}", expected, reason, len(data)))
        print(f"[OK] {expected}/{name} — {reason}, {len(data)} bytes")

    try:
        # utf-8-sig: Excel needs the byte order mark to read non-Latin names
        with open(output_dir / "index.csv", "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(("file", "expected", "reason", "bytes"))
            writer.writerows(rows)
    except OSError as e:
        print(f"[FAIL] index.csv — {e}", file=sys.stderr)
        return False
    print()
    print(f"{len(rows)} files, expected results are in index.csv")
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


def parse_single_size(value: str) -> tuple[int, int]:
    sizes = parse_sizes(value)
    if len(sizes) > 1:
        raise argparse.ArgumentTypeError(f"invalid size '{value}', expected one size")
    return sizes[0]


def parse_accept(value: str) -> list[str]:
    """Parse "JPG, png" into a list of formats without duplicates."""
    formats = []
    for item in value.split(","):
        ext = item.strip().lower().lstrip(".")
        ext = "jpg" if ext == "jpeg" else ext
        if ext not in FORM_FORMATS:
            raise argparse.ArgumentTypeError(
                f"invalid format '{item}', expected {', '.join(FORM_FORMATS)}"
            )
        if ext not in formats:
            formats.append(ext)
    return formats


def parse_file_size(value: str) -> tuple[str, int]:
    """Parse "5MB" into a label for file names and a number of bytes."""
    match = re.fullmatch(r"([0-9]{1,9})(B|KB|MB)?", value.strip().upper())
    if not match:
        raise argparse.ArgumentTypeError(
            f"invalid file size '{value}', expected e.g. 5MB, 500KB or 5000000"
        )
    unit = match[2] or "B"
    size = int(match[1]) * SIZE_UNITS[unit]
    if not 1 <= size <= MAX_FILE_SIZE:
        raise argparse.ArgumentTypeError(
            f"invalid file size '{value}', must be from 1 byte to 500MB"
        )
    return f"{int(match[1])}{unit}", size


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Resize images to exact dimensions for upload testing.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "inputs", nargs="*", type=Path, metavar="image_or_folder",
        help="image file, or folder with images (subfolders are skipped); "
        "a generated picture is used if there is none but an option is given",
    )
    parser.add_argument(
        "--sizes", type=parse_sizes, metavar="WxH,WxH",
        help="comma-separated output sizes "
        "(default: 1920x1080,1280x720,800x600,400x300)",
    )
    parser.add_argument(
        "--format", choices=["jpg", "png", "webp"],
        help="convert outputs to this format (default: same as the source)",
    )
    parser.add_argument(
        "--file-size", type=parse_file_size, metavar="SIZE",
        help="also create images just under, exactly at and just over this file size, "
        "e.g. 5MB, 500KB or 5000000 (1MB = 1024*1024 bytes)",
    )
    parser.add_argument(
        "--output", type=Path, metavar="DIR",
        help="create the output folders in DIR instead of next to the source",
    )
    form = parser.add_argument_group(
        "upload form testing",
        "Create files that a form must accept and must reject, with an index.csv. "
        "--file-size is then the limit of the form.",
    )
    form.add_argument(
        "--accept", type=parse_accept, metavar="FORMATS",
        help="comma-separated formats the form accepts: jpg, png, webp, gif",
    )
    form.add_argument(
        "--min", type=parse_single_size, metavar="WxH",
        help="smallest dimensions the form accepts, e.g. 300x300",
    )
    form.add_argument(
        "--max", type=parse_single_size, metavar="WxH",
        help="largest dimensions the form accepts, e.g. 4000x4000",
    )
    args = parser.parse_args()

    if args.accept:
        if args.sizes or args.format:
            parser.error("--accept cannot be used with --sizes or --format")
        if len(args.inputs) > 1 or any(map(os.path.isdir, args.inputs)):
            parser.error("--accept takes one image file at most")
        if args.min and args.max and (
            args.min[0] > args.max[0] or args.min[1] > args.max[1]
        ):
            parser.error("--min is larger than --max")
    elif args.min or args.max:
        parser.error("--min and --max need --accept")
    elif not (args.inputs or args.sizes or args.format or args.file_size):
        parser.error("give an image or a folder, or an option to use a generated picture")
    return args


def main():
    args = parse_args()
    if args.inputs:
        run(args)
        return
    args.output = args.output or Path(".")
    with tempfile.TemporaryDirectory() as folder:
        args.inputs = [draw_sample(Path(folder) / "sample.jpg")]
        run(args)


def run(args: argparse.Namespace):
    if args.accept:
        path = args.inputs[0]
        output_dir = (args.output or path.parent) / f"{path.stem}_form_test"
        if not create_form_files(
            path, output_dir, args.accept, args.min, args.max, args.file_size
        ):
            sys.exit(1)
        return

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
        if not process_image(
            path, output_dir, args.sizes or TARGET_SIZES, args.format, args.file_size
        ):
            failed.append(path)

    if failed:
        if len(images) > 1:
            names = ", ".join(str(path) for path in failed)
            print(f"ERROR: Failed inputs: {names}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
