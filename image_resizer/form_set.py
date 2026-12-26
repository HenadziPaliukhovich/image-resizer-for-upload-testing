"""The set of files for testing one upload form, with the expected results."""

import csv
import functools
import io
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

from image_resizer.padding import MIN_GIF_PADDING, pad_image
from image_resizer.resizing import JPEG_QUALITY, cover_crop, prepare_image

MAX_SIDE = 8000

# Formats an upload form can accept, and the extensions they are uploaded with
FORM_FORMATS = {
    "jpg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
    "gif": "GIF",
    "avif": "AVIF",
    "heic": "HEIF",
    "svg": "SVG",
}
OTHER_FORMATS = {"bmp": "BMP", "tiff": "TIFF", "pdf": "PDF"}
ONLY_IN_FULL = ("avif", "heic")  # as formats that the form does not accept
FORM_IMAGE_SIZE = (640, 480)  # used where the size in pixels is not being tested

# These encoders spend many seconds on a large image to save a few bytes
FAST_OPTIONS = {"AVIF": {"speed": 9}, "HEIF": {"enc_params": {"preset": "ultrafast"}}}

EXPECTATIONS = ("accept", "reject", "decide")

HUGE_SIDE = 10000
HUGE_FILE_SIZE = 20 * 1024  # more than the file really takes

# Places in the TIFF structure of EXIF data
ORIENTATION_TAG, MAKE_TAG, MODEL_TAG, DATE_TAG, GPS_TAG = 0x112, 0x10F, 0x110, 0x132, 0x8825


@dataclass
class FormRules:
    """What the form accepts."""

    accept: list[str]
    min_size: tuple[int, int] | None = None
    max_size: tuple[int, int] | None = None
    file_size: tuple[str, int] | None = None
    full: bool = False
    # Expected results agreed by the team, by file name
    expect: dict[str, str] = field(default_factory=dict)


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


def svg_file(width: int, height: int, content: str = "", file_size: int = 0) -> bytes:
    """Return a small vector picture, filled up with spaces to file_size."""
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        'viewBox="0 0 4 3">\n<rect width="4" height="3" fill="#dfe7ee"/>\n'
        f'<circle cx="2" cy="1.5" r="1" fill="#2471a3"/>\n{content}'
    ).encode()
    end = b"</svg>\n"
    padding = file_size - len(head) - len(end)
    if file_size and padding < 0:
        raise ValueError(f"an SVG image takes more than {file_size} bytes")
    return b"".join((head, b" " * max(padding, 0), end))


def png_file(width: int, height: int, depth: int, color_type: int, rows) -> bytes:
    """Encode raw rows as PNG, for kinds of PNG that Pillow cannot write."""
    compressor = zlib.compressobj(9)
    body = b"".join(compressor.compress(b"\0" + row) for row in rows) + compressor.flush()
    header = (
        width.to_bytes(4, "big") + height.to_bytes(4, "big")
        + bytes((depth, color_type, 0, 0, 0))
    )
    chunks = [(b"IHDR", header), (b"IDAT", body), (b"IEND", b"")]
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        len(data).to_bytes(4, "big") + kind + data + zlib.crc32(kind + data).to_bytes(4, "big")
        for kind, data in chunks
    )


def png_48_bit(img: Image.Image) -> bytes:
    """Encode with 16 bits per channel, as photo editors do."""
    data = img.convert("RGB").tobytes()
    row_size = img.width * 3

    def rows():
        for start in range(0, len(data), row_size):
            # each byte twice: 0xAB becomes 0xABAB, the same share of the full range
            row = bytearray(row_size * 2)
            row[::2] = row[1::2] = data[start:start + row_size]
            yield row

    return png_file(img.width, img.height, 16, 2, rows())


def gps_exif() -> Image.Exif:
    """Metadata of a phone photo taken at the Royal Observatory in Greenwich."""
    exif = Image.Exif()
    exif[MAKE_TAG] = "Test Camera"
    exif[MODEL_TAG] = "Upload Test"
    exif[DATE_TAG] = "2026:01:01 12:00:00"
    exif[GPS_TAG] = {1: "N", 2: (51.0, 28.0, 40.0), 3: "W", 4: (0.0, 0.0, 5.0)}
    return exif


def encode_within(
    img: Image.Image, output_format: str, limit: int | None, **extra
) -> bytes:
    """Encode the image, giving up detail until it takes no more than limit bytes."""
    flat = Image.new(img.mode, img.size, img.getpixel((0, 0)))
    if output_format in ("JPEG", "WEBP", "PDF"):
        attempts = [(img, {"quality": quality}) for quality in (JPEG_QUALITY, 75, 40)]
        attempts.append((flat, {"quality": 40}))
    elif output_format in ("AVIF", "HEIF"):
        attempts = [(img, {"quality": quality}) for quality in (75, 40)]
        attempts.append((flat, {"quality": 40}))
    elif img.mode == "RGB":
        attempts = [
            (img, {}),
            (img.quantize(16), {}),
            (flat.convert("1", dither=Image.Dither.NONE), {}),
        ]
    else:
        attempts = [(img, {}), (flat, {})]
    for attempt, options in attempts:
        options |= extra
        if output_format == "WEBP":
            # extended layout, see save_limit_images
            options.setdefault("exif", Image.Exif())
        elif output_format in FAST_OPTIONS:
            options |= FAST_OPTIONS[output_format]
        elif output_format == "TIFF":
            options["compression"] = "tiff_lzw"
        elif output_format == "PDF":
            # The same set must be the same bytes every time
            options |= {"creationDate": None, "modDate": None}
        buffer = io.BytesIO()
        attempt.save(buffer, output_format, **options)
        if limit is None or buffer.tell() <= limit:
            return buffer.getvalue()
    raise ValueError(
        f"a {img.width}x{img.height} {output_format} image takes more than {limit} bytes"
    )


def form_files(img: Image.Image, rules: FormRules):
    """Yield (name, expected result, reason, make_bytes) for each file of the set.

    Every file to be rejected breaks exactly one rule, so a form that lets it
    through is missing that check.
    """
    label, limit = rules.file_size or ("", None)
    low = rules.min_size or (1, 1)
    high = rules.max_size or (MAX_SIDE, MAX_SIDE)
    width, height = (
        min(max(FORM_IMAGE_SIZE[i], low[i]), high[i]) for i in (0, 1)
    )

    def picture(w, h, output_format):
        if output_format == "SVG":
            return svg_file(w, h)
        return encode_within(cover_crop(img, w, h), output_format, limit)

    @functools.cache
    def usual_picture(output_format, room):
        return encode_within(cover_crop(img, width, height), output_format, room)

    def usual(output_format):
        if output_format == "SVG":
            return lambda: svg_file(width, height)
        return lambda: usual_picture(output_format, limit)

    def limited(output_format, size, smallest):
        if output_format == "SVG":
            return lambda: svg_file(width, height, file_size=size)
        room = smallest - MIN_GIF_PADDING - 1
        return lambda: pad_image(usual_picture(output_format, room), output_format, size)

    def truncated(output_format):
        def make():
            data = usual(output_format)()
            return data[:len(data) // 2]
        return make

    for ext in rules.accept:
        output_format = FORM_FORMATS[ext]

        sizes = [(width, height, "accept", "ordinary image")]
        if rules.min_size and ext != "svg":
            sizes += [
                (low[0], low[1], "accept", "smallest allowed dimensions"),
                (low[0] - 1, low[1], "reject", "width 1 px below the minimum"),
                (low[0], low[1] - 1, "reject", "height 1 px below the minimum"),
            ]
        if rules.max_size and ext != "svg":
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
                functools.partial(picture, w, h, output_format),
            )

        if limit:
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
                    limited(output_format, size, limit - step),
                )

        yield (
            f"truncated.{ext}", "reject", "second half of the file is missing",
            truncated(output_format),
        )
        yield f"empty.{ext}", "reject", "zero bytes", lambda: b""
        yield f"bmp_renamed.{ext}", "reject", f"BMP image renamed to .{ext}", usual("BMP")
        yield (
            f"text_renamed.{ext}", "reject", f"text file renamed to .{ext}",
            lambda: b"This is not an image.\n",
        )

    first = rules.accept[0]
    usual_first = usual(FORM_FORMATS[first])
    yield f"uppercase.{first.upper()}", "accept", "extension in capitals", usual_first
    if "jpg" in rules.accept:
        yield "photo.jpeg", "accept", "the other extension of JPG", usual("JPEG")
    yield f"фото (1) é.{first}", "accept", "spaces and non-Latin letters in the name", usual_first
    yield f"{first}_renamed.txt", "reject", "image with a wrong extension", usual_first

    for ext, output_format in {**FORM_FORMATS, **OTHER_FORMATS}.items():
        if ext in rules.accept or ext == "svg" or ext in ONLY_IN_FULL and not rules.full:
            continue
        yield f"photo.{ext}", "reject", "format is not accepted", usual(output_format)
    if "svg" not in rules.accept:
        yield "drawing.svg", "reject", "format is not accepted", usual("SVG")
    yield "notes.txt", "reject", "not an image", lambda: b"This is not an image.\n"

    if len(rules.accept) > 1:
        other = rules.accept[1]
        yield (
            f"{other}_renamed.{first}", "decide",
            f"{other} image renamed to .{first}: both are accepted, the rules do not "
            "say what happens on a mismatch",
            usual(FORM_FORMATS[other]),
        )

    if rules.full:
        yield from name_files(first, usual_first)
        yield from content_files(cover_crop(img, width, height), rules)
        side = max(*low, min(FORM_IMAGE_SIZE + high))
        if "jpg" in rules.accept and side <= min(high):
            # Square, so that both orientations are inside the limits
            sideways = cover_crop(img, side, side).transpose(Image.Transpose.ROTATE_90)
            exif = Image.Exif()
            exif[ORIENTATION_TAG] = 6
            yield (
                "rotated.jpg", "accept",
                "stored sideways with an EXIF orientation; check that it is shown upright",
                lambda: encode_within(sideways, "JPEG", limit, exif=exif),
            )


def name_files(ext: str, make_bytes):
    """Yield ordinary images with names that forms often handle wrongly."""
    long_name = "long_name_".ljust(199 - len(ext), "x")
    cases = [
        (f"{long_name}.{ext}", "accept", "200 characters in the name"),
        (f"photo.final.v2.{ext}", "accept", "several dots in the name"),
        (
            f"Bob's 100% & #1+2=3.{ext}", "accept",
            "characters that need escaping in HTML and in URLs",
        ),
        (f"صورة 🏞️.{ext}", "accept", "right-to-left letters and an emoji in the name"),
        (
            f"photo.{ext}.php", "reject",
            "double extension, the last one is not accepted (inside is an ordinary image)",
        ),
        (
            f"photo.php.{ext}", "decide",
            "script extension in the middle of the name (inside is an ordinary image): "
            "some servers treat such a file as a script",
        ),
        ("no_extension", "decide", "ordinary image without an extension"),
    ]
    for name, expected, reason in cases:
        yield name, expected, reason, make_bytes


def content_files(img: Image.Image, rules: FormRules):
    """Yield less usual but valid images of the accepted formats."""
    limit = rules.file_size and rules.file_size[1]

    def encoded(output_format, picture=img, **options):
        return lambda: encode_within(picture, output_format, limit, **options)

    faded = img.copy()
    faded.putalpha(Image.linear_gradient("L").resize(img.size))
    # Simple frames, to fit into a low file size limit
    frames = [Image.new("RGB", img.size, "#dfe7ee") for _ in range(3)]
    for index, frame in enumerate(frames):
        left = index * img.width // 3
        ImageDraw.Draw(frame).rectangle(
            (left, 0, left + img.width // 3, img.height), fill="#2471a3"
        )
    animation = {
        "picture": frames[0],
        "save_all": True,
        "append_images": frames[1:],
        "duration": 300,
        "loop": 0,
    }
    animated = "animation: agree whether it is allowed and whether it must keep moving"
    transparent = "transparent areas; check what the published copy shows there"

    if "jpg" in rules.accept:
        yield (
            "cmyk.jpg", "accept",
            "CMYK colours, as saved by print software; check the published colours",
            encoded("JPEG", img.convert("CMYK")),
        )
        yield "grayscale.jpg", "accept", "one colour channel", encoded("JPEG", img.convert("L"))
        yield "progressive.jpg", "accept", "progressive JPG", encoded("JPEG", progressive=True)
    if "png" in rules.accept:
        yield "transparent.png", "accept", transparent, encoded("PNG", faded)
        yield "palette.png", "accept", "palette of 16 colours", encoded("PNG", img.quantize(16))

        def deep():
            data = png_48_bit(img)
            if limit and len(data) > limit:
                data = png_48_bit(Image.new("RGB", img.size, img.getpixel((0, 0))))
            if limit and len(data) > limit:
                raise ValueError(f"a 16-bit PNG image takes more than {limit} bytes")
            return data

        yield "16bit.png", "accept", "16 bits per colour channel", deep
        if limit is None or limit >= HUGE_FILE_SIZE:
            reason = f"{HUGE_SIDE}x{HUGE_SIDE} px in a very small file"
            yield (
                "huge.png", "reject" if rules.max_size else "decide",
                reason if rules.max_size else f"{reason}: the rules set no maximum, but "
                "opening it takes a lot of memory",
                lambda: png_file(
                    HUGE_SIDE, HUGE_SIDE, 1, 0,
                    (bytes(HUGE_SIDE // 8) for _ in range(HUGE_SIDE)),
                ),
            )
    if "webp" in rules.accept:
        yield "transparent.webp", "accept", transparent, encoded("WEBP", faded)
        yield "lossless.webp", "accept", "lossless WebP", encoded("WEBP", lossless=True)
        yield "animated.webp", "decide", animated, encoded("WEBP", **animation)
    if "gif" in rules.accept:
        yield "animated.gif", "decide", animated, encoded("GIF", **animation)
    if "svg" in rules.accept:
        yield (
            "script.svg", "decide",
            "has a script element (empty, it does nothing): the form should refuse the "
            "file or publish it without the script",
            lambda: svg_file(*img.size, content="<script></script>\n"),
        )
    for ext in rules.accept:
        if ext not in ("gif", "svg"):
            yield (
                f"gps.{ext}", "accept",
                "GPS location and camera in the metadata; check that the published "
                "copy has none",
                encoded(FORM_FORMATS[ext], exif=gps_exif()),
            )


def create_form_files(
    input_path: Path, output_dir: Path, rules: FormRules, quiet: bool = False
) -> bool:
    """Create the files for testing one upload form and their index."""
    try:
        with Image.open(input_path) as source:
            img = prepare_image(source, "JPEG").convert("RGB")
    except Exception as e:
        print(f"ERROR: Cannot read image {input_path} — {e}", file=sys.stderr)
        return False

    files = list(form_files(img, rules))
    unknown = rules.expect.keys() - {name for name, *_ in files}
    if unknown:
        print(
            f"ERROR: The set has no such files: {', '.join(sorted(unknown))} "
            "(from [expect] in the profile)",
            file=sys.stderr,
        )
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
    if not quiet:
        print(f"Output folder: {output_dir.resolve()}")
        print()

    skipped = []
    if "HEIF" not in Image.SAVE:
        skipped = [item for item in files if item[0] == "photo.heic"]
        files = [item for item in files if item not in skipped]

    rows = []
    success = True
    for name, expected, reason, make_bytes in files:
        expected = rules.expect.get(name, expected)
        out_path = output_dir / expected / name
        try:
            data = make_bytes()
            out_path.parent.mkdir(exist_ok=True)
            out_path.write_bytes(data)
        except Exception as e:
            out_path.unlink(missing_ok=True)  # e.g. a part of the file on a full disk
            print(f"[FAIL] {expected}/{name} — {e}", file=sys.stderr)
            success = False
            continue
        size = len(data)
        del data  # can be 500 MB, do not keep it while the next file is made
        rows.append((f"{expected}/{name}", expected, reason, size))
        if not quiet:
            print(f"[OK] {expected}/{name} — {reason}, {size} bytes")

    try:
        # utf-8-sig: Excel needs the byte order mark to read non-Latin names
        with open(output_dir / "index.csv", "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(("file", "expected", "reason", "bytes"))
            writer.writerows(rows)
    except OSError as e:
        print(f"[FAIL] index.csv — {e}", file=sys.stderr)
        return False
    if skipped:
        print("[SKIP] photo.heic — needs the pillow-heif package, see README", file=sys.stderr)
    if not quiet:
        print()
        print(f"{len(rows)} files, expected results are in index.csv")
    return success
