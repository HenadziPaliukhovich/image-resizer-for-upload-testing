"""The image-resizer command."""

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

try:
    from PIL import Image
except ImportError:
    print("ERROR: Pillow is not installed. Run: pip install Pillow", file=sys.stderr)
    sys.exit(1)

from image_resizer import __version__
from image_resizer.check import (
    MIN_REMOTE_DELAY, CheckError, Target, expand_variables, read_index, run_check,
)
from image_resizer.form_profile import (
    ProfileError, load_profile, option_list, save_profile,
)
from image_resizer.form_set import (
    FORM_FORMATS, MAX_SIDE, FormRules, create_form_files, draw_sample,
)
from image_resizer.report import WRITERS, summary, write_report
from image_resizer.resizing import (
    HEIC_HINT, TARGET_SIZES, find_images, pick_output_dir, process_image,
)

SIZE_UNITS = {"B": 1, "KB": 1024, "MB": 1024 * 1024}
MAX_FILE_SIZE = 500 * 1024 * 1024

DESCRIPTION = "Create image files for testing upload forms."
EXAMPLES = """examples:
  image-resizer --accept jpg,png --min 300x300 --max 4000x4000 --file-size 5MB
      files that this form must accept and must reject, with an index.csv
  image-resizer --profile avatar.toml
      the same set again, from rules saved with --save-profile
  image-resizer check avatar_form_test --url http://localhost:8000/upload
      upload the set to your form and compare its answers with the index
  image-resizer photo.jpg --sizes 1920x1080,500x500 --format webp
      resize your own picture

see also: image-resizer check --help
"""
CHECK_DESCRIPTION = """Upload a set of files to your own form, one by one, and compare what it accepts
with the expected results. Without a folder the set is created from the rules in
the options or in the profile and removed afterwards.

Check only systems that you own or are allowed to test: the accepted files stay
on the server, and most of the others are invalid on purpose."""
CHECK_EPILOG = """how answers are understood:
  accepted    HTTP 200-299, see --accepted-status
  rejected    HTTP 400, 413, 415 or 422, see --rejected-status; or --rejected-text
              is in the answer
  error       anything else, e.g. 401, 404, 500 or no answer

exit code:
  0  every file got the expected answer
  1  a wrong decision, an error, or not all files were sent
  2  wrong command line, profile or folder; nothing was sent
"""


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
        ext = {"jpeg": "jpg", "heif": "heic"}.get(ext, ext)
        if ext not in FORM_FORMATS:
            raise argparse.ArgumentTypeError(
                f"invalid format '{item}', expected {', '.join(FORM_FORMATS)}"
            )
        if ext == "heic" and "HEIF" not in Image.SAVE:
            raise argparse.ArgumentTypeError(HEIC_HINT)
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


def parse_statuses(value: str) -> set[int]:
    """Parse "200-299,302" into a set of HTTP status codes."""
    statuses = set()
    for item in value.split(","):
        match = re.fullmatch(r"([1-5][0-9]{2})(?:-([1-5][0-9]{2}))?", item.strip())
        if not match or int(match[2] or match[1]) < int(match[1]):
            raise argparse.ArgumentTypeError(
                f"invalid status '{item}', expected e.g. 200-299 or 302"
            )
        statuses.update(range(int(match[1]), int(match[2] or match[1]) + 1))
    return statuses


def parse_url(value: str) -> str:
    try:
        parts = urlsplit(value)
        valid = parts.scheme in ("http", "https") and parts.hostname and parts.port != 0
    except ValueError:
        valid = False
    if not valid or not value.isascii() or re.search(r"\s", value):
        raise argparse.ArgumentTypeError(
            "invalid address, expected e.g. https://staging.example.com/upload"
        )
    if "@" in parts.netloc:
        raise argparse.ArgumentTypeError(
            "the address must not contain a password, use --header 'Authorization: ...'"
        )
    return value


def parse_header(value: str) -> tuple[str, str]:
    name, colon, text = value.partition(":")
    if not colon:
        # The text can be a token, so it is not repeated in the message
        raise argparse.ArgumentTypeError("invalid header without a colon, expected 'Name: value'")
    if not re.fullmatch(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+", name) or re.search(
        r"[\r\n]", text
    ):
        raise argparse.ArgumentTypeError(f"invalid header '{name}', expected 'Name: value'")
    if name.lower() in ("content-type", "content-length", "transfer-encoding"):
        raise argparse.ArgumentTypeError(f"header '{name}' is set by the check itself")
    return name, text.strip()


def parse_field(value: str) -> tuple[str, str]:
    name, equals, text = value.partition("=")
    if not equals or not name:
        raise argparse.ArgumentTypeError(f"invalid form field '{value}', expected name=value")
    return name, text


def parse_seconds(value: str) -> float:
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,3})?", value):
        raise argparse.ArgumentTypeError(f"invalid number of seconds '{value}'")
    return float(value)


def parse_report(value: str) -> Path:
    path = Path(value)
    if path.suffix.lower() not in WRITERS:
        raise argparse.ArgumentTypeError(
            f"invalid report '{value}', the name must end with {', '.join(WRITERS)}"
        )
    if not path.absolute().parent.is_dir():
        raise argparse.ArgumentTypeError(f"no such folder: {path.parent}")
    return path


def add_form_options(parser: argparse.ArgumentParser, description: str) -> None:
    form = parser.add_argument_group("rules of the form", description)
    form.add_argument(
        "--accept", type=parse_accept, metavar="FORMATS",
        help=f"comma-separated formats the form accepts: {', '.join(FORM_FORMATS)}",
    )
    form.add_argument(
        "--min", type=parse_single_size, metavar="WxH",
        help="smallest dimensions the form accepts, e.g. 300x300",
    )
    form.add_argument(
        "--max", type=parse_single_size, metavar="WxH",
        help="largest dimensions the form accepts, e.g. 4000x4000",
    )
    form.add_argument(
        "--full", action=argparse.BooleanOptionalAction, default=False,
        help="add difficult names and less usual images: CMYK, 16-bit, transparent, "
        "animated, rotated, with GPS location, very large",
    )
    form.add_argument(
        "--profile", type=Path, metavar="FILE",
        help="take the rules from a TOML file; other options override it",
    )


def add_file_size(parser, text: str) -> None:
    parser.add_argument(
        "--file-size", type=parse_file_size, metavar="SIZE",
        help=f"{text}, e.g. 5MB, 500KB or 5000000 (1MB = 1024*1024 bytes)",
    )


def check_form_options(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.min and args.max and (
        args.min[0] > args.max[0] or args.min[1] > args.max[1]
    ):
        parser.error("--min is larger than --max")


def parse_with_profile(
    parser: argparse.ArgumentParser, argv: list[str], upload: bool = False
) -> argparse.Namespace:
    """Parse the options, with those from the profile before them."""
    finder = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    finder.add_argument("--profile", type=Path)
    try:
        path = finder.parse_known_args(argv)[0].profile
    except argparse.ArgumentError:
        path = None  # reported by the main parser
    if not path:
        args = parser.parse_intermixed_args(argv)
        args.image, args.expect = None, {}
        return args

    try:
        profile = load_profile(path)
        options = option_list(profile, path)
        if upload:
            options += option_list(profile.get("upload", {}), path)
    except ProfileError as e:
        parser.error(str(e))
    args = parser.parse_intermixed_args(options + argv)
    args.expect = profile.get("expect", {})
    # Relative to the profile, so that it works from any folder
    args.image = path.parent / str(profile["image"]) if "image" in profile else None
    return args


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="image-resizer", description=DESCRIPTION, epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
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
        "--format", choices=["jpg", "png", "webp", "avif"],
        help="convert outputs to this format (default: same as the source)",
    )
    add_file_size(
        parser, "also create images just under, exactly at and just over this file size"
    )
    parser.add_argument(
        "--output", type=Path, metavar="DIR",
        help="create the output folders in DIR instead of next to the source",
    )
    add_form_options(
        parser,
        "Create files that a form must accept and must reject, with an index.csv. "
        "--file-size is then the limit of the form.",
    )
    parser.add_argument(
        "--save-profile", type=Path, metavar="FILE",
        help="save the rules of the form to a TOML file for --profile",
    )
    args = parse_with_profile(parser, argv)

    if args.accept:
        if args.sizes or args.format:
            parser.error("--accept cannot be used with --sizes or --format")
        if len(args.inputs) > 1 or any(map(os.path.isdir, args.inputs)):
            parser.error("--accept takes one image file at most")
        check_form_options(parser, args)
        if args.save_profile:
            save_rules(parser, args)
    elif args.min or args.max or args.full or args.save_profile:
        parser.error("--min, --max, --full and --save-profile need --accept")
    elif not (args.inputs or args.sizes or args.format or args.file_size):
        parser.error("give an image or a folder, or an option to use a generated picture")
    return args


def save_rules(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    image = args.inputs[0] if args.inputs else args.image
    settings = {
        "accept": args.accept,
        "min": args.min and "x".join(map(str, args.min)),
        "max": args.max and "x".join(map(str, args.max)),
        "file-size": args.file_size and args.file_size[0],
        "full": args.full,
    }
    try:
        if image:
            folder = args.save_profile.absolute().parent
            settings["image"] = Path(os.path.relpath(image, folder)).as_posix()
        save_profile(args.save_profile, settings)
    except (ProfileError, ValueError) as e:
        parser.error(str(e))


def parse_check_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="image-resizer check", description=CHECK_DESCRIPTION, epilog=CHECK_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False,
    )
    parser.add_argument(
        "folder", nargs="?", type=Path, help="folder with a set and its index.csv",
    )
    parser.add_argument(
        "--url", type=parse_url, help="address that the form sends the file to",
    )
    parser.add_argument(
        "--field", default="file", metavar="NAME",
        help="name of the file field in the form (default: file)",
    )
    parser.add_argument(
        "--form", type=parse_field, action="append", default=[], metavar="NAME=VALUE",
        help="another field to send with each file, can be repeated",
    )
    parser.add_argument(
        "--header", type=parse_header, action="append", default=[], metavar="'NAME: VALUE'",
        help="request header, can be repeated; ${NAME} in the value is taken from the "
        "environment, so that a token is not in the command or in the profile",
    )
    parser.add_argument(
        "--accepted-status", type=parse_statuses, metavar="CODES", default="200-299",
        help="statuses that mean the file is accepted (default: 200-299)",
    )
    parser.add_argument(
        "--rejected-status", type=parse_statuses, metavar="CODES", default="400,413,415,422",
        help="statuses that mean the file is rejected (default: 400,413,415,422)",
    )
    parser.add_argument(
        "--rejected-text", metavar="TEXT",
        help="text of the answer that means the file is rejected, for forms that "
        "always answer with 200",
    )
    parser.add_argument(
        "--delay", type=parse_seconds, metavar="SECONDS", default="0.5",
        help=f"pause between uploads (default: 0.5, at least {MIN_REMOTE_DELAY} "
        "unless the form is on this computer)",
    )
    parser.add_argument(
        "--timeout", type=parse_seconds, metavar="SECONDS", default="60",
        help="how long to wait for the server (default: 60)",
    )
    parser.add_argument(
        "--report", type=parse_report, action="append", default=[], metavar="FILE",
        help="write a report: .xml for CI (JUnit), .html or .md; can be repeated",
    )
    add_form_options(parser, "To create a set for this check. Not used with a folder.")
    add_file_size(parser, "largest file the form accepts")
    args = parse_with_profile(parser, argv, upload=True)

    if not args.url:
        parser.error("--url is missing, there is no default address")
    if not args.folder and not args.accept:
        parser.error("give a folder with a set, or --accept or --profile to create one")
    if args.accepted_status & args.rejected_status:
        parser.error("the same status is in --accepted-status and --rejected-status")
    if not args.timeout:
        parser.error("--timeout must be more than 0")
    check_form_options(parser, args)
    try:
        args.header = [(name, expand_variables(value)) for name, value in args.header]
        if any(re.search(r"[\r\n]", value) for _, value in args.header):
            raise CheckError("a header value from the environment has a line break")
    except CheckError as e:
        parser.error(str(e))
    return args


def form_rules(args: argparse.Namespace) -> FormRules:
    return FormRules(args.accept, args.min, args.max, args.file_size, args.full, args.expect)


def main():
    for stream in (sys.stdout, sys.stderr):
        # File names in other alphabets must not stop the work on an old console
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    argv = sys.argv[1:]
    try:
        if argv[:1] == ["check"]:
            check(parse_check_args(argv[1:]))
        else:
            create(parse_args(argv))
    except KeyboardInterrupt:
        sys.exit(130)


def create(args: argparse.Namespace):
    if not args.inputs and args.image:
        args.inputs = [args.image]
        args.output = args.output or Path(".")
    if args.inputs:
        run(args)
        return
    args.output = args.output or Path(".")
    with tempfile.TemporaryDirectory() as folder:
        args.inputs = [draw_sample(Path(folder) / "sample.jpg")]
        run(args)


def check(args: argparse.Namespace):
    target = Target(
        args.url, args.field, args.form, args.header, args.accepted_status,
        args.rejected_status, args.rejected_text, args.delay, args.timeout,
    )
    if not target.is_local:
        target.delay = max(target.delay, MIN_REMOTE_DELAY)

    with tempfile.TemporaryDirectory() as temporary:
        folder = args.folder
        if not folder:
            print("Creating the files...", file=sys.stderr)
            folder = Path(temporary) / "set"
            image = args.image or draw_sample(Path(temporary) / "sample.jpg")
            if not create_form_files(image, folder, form_rules(args), quiet=True):
                sys.exit(1)
        try:
            results = read_index(folder)
            finished = run_check(target, folder, results)
        except CheckError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(2)

    print()
    print(summary(results))
    for path in args.report:
        try:
            write_report(path, results, target.public_url)
        except OSError as e:
            print(f"ERROR: Cannot write report {path} — {e}", file=sys.stderr)
            finished = False
        else:
            print(f"Report: {path}")
    if not finished or any(r.verdict not in ("passed", "decide") for r in results):
        sys.exit(1)


def run(args: argparse.Namespace):
    if args.accept:
        path = args.inputs[0]
        name = args.profile.stem if args.profile else path.stem
        output_dir = (args.output or path.parent) / f"{name}_form_test"
        if not create_form_files(path, output_dir, form_rules(args)):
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
