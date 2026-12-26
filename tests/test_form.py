"""TC-F: Files for testing one upload form, checked against a real local form."""

import csv
import email
import http.client
import io
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from PIL import Image
import pytest

from tests.conftest import RESIZE_SCRIPT, make_image

EXTENSIONS = {"JPEG": {".jpg", ".jpeg"}, "PNG": {".png"}, "WEBP": {".webp"}, "GIF": {".gif"}}


def run(*args, cwd=None):
    return subprocess.run(
        [sys.executable, RESIZE_SCRIPT, *map(str, args)],
        capture_output=True, text=True, cwd=cwd,
    )


def read_index(folder: Path) -> list[dict]:
    with open(folder / "index.csv", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class UploadForm(BaseHTTPRequestHandler):
    """Answers 201 to a file that follows the rules and 422 to any other."""

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        head = f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode()
        part = email.message_from_bytes(head + body).get_payload()[0]
        name = part.get_filename()
        problem = self.server.problem(name, part.get_payload(decode=True))
        self.send_response(422 if problem else 201)
        self.end_headers()
        self.wfile.write((problem or "saved").encode())

    def log_message(self, *args):
        pass


def rules(formats, low, high, limit, skip=None):
    """Return a check of an uploaded file; skip names a rule the form forgets."""
    def problem(name, data):
        extension = Path(name).suffix.lower()
        allowed = set().union(*(EXTENSIONS[f] for f in formats))
        if skip != "extension" and extension not in allowed:
            return "extension"
        if skip != "size" and len(data) > limit:
            return "size"
        try:
            with Image.open(io.BytesIO(data)) as img:
                kind, dimensions = img.format, img.size
                if skip != "damage":
                    img.load()
        except Exception:
            return "damage"
        if skip != "content" and kind not in formats:
            return "content"
        if skip != "minimum" and (dimensions[0] < low[0] or dimensions[1] < low[1]):
            return "minimum"
        if skip != "maximum" and (dimensions[0] > high[0] or dimensions[1] > high[1]):
            return "maximum"
        return None
    return problem


@pytest.fixture
def upload():
    server = HTTPServer(("127.0.0.1", 0), UploadForm)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def send(folder, problem):
        """Upload every indexed file and return the ones with an unexpected answer."""
        server.problem = problem
        unexpected = set()
        for row in read_index(folder):
            path = folder / row["file"]
            head = (
                "--limit\r\nContent-Disposition: form-data; name=\"file\"; "
                f"filename=\"{path.name}\"\r\nContent-Transfer-Encoding: binary\r\n\r\n"
            )
            body = head.encode() + path.read_bytes() + b"\r\n--limit--\r\n"
            connection = http.client.HTTPConnection(*server.server_address)
            connection.request(
                "POST", "/", body, {"Content-Type": "multipart/form-data; boundary=limit"}
            )
            status = connection.getresponse().status
            connection.close()
            result = {201: "accept", 422: "reject"}[status]
            if row["expected"] not in (result, "decide"):
                unexpected.add(row["file"])
        return unexpected

    yield send
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def form_set(tmp_path_factory):
    folder = tmp_path_factory.mktemp("form")
    result = run(
        "--accept", "jpg,png", "--min", "300x300", "--max", "4000x4000",
        "--file-size", "5MB", cwd=folder,
    )
    assert result.returncode == 0, result.stderr
    return folder / "sample_form_test"


FORM = (("JPEG", "PNG"), (300, 300), (4000, 4000), 5 * 1024 * 1024)


# TC-F-01 — a form that follows its rules gives the expected result for every file
def test_correct_form_matches_index(form_set, upload):
    rows = read_index(form_set)
    on_disk = {str(p.relative_to(form_set)) for p in form_set.rglob("*.*")}
    assert {row["file"] for row in rows} == on_disk - {"index.csv"}
    assert len(rows) == 40
    for row in rows:
        assert (form_set / row["file"]).stat().st_size == int(row["bytes"])
        assert row["file"].startswith(row["expected"] + "/")
    assert upload(form_set, rules(*FORM)) == set()


# TC-F-02 — a form that forgets one rule is caught, by the files for that rule only
@pytest.mark.parametrize(
    "forgotten,found",
    [
        ("extension", {"jpg_renamed.txt"}),
        ("size", {"5MB_over.jpg", "5MB_over.png"}),
        ("damage", {"truncated.jpg", "truncated.png"}),
        ("content", {"bmp_renamed.jpg", "bmp_renamed.png"}),
        ("minimum", {"299x300.jpg", "300x299.jpg", "299x300.png", "300x299.png"}),
        ("maximum", {"4001x4000.jpg", "4000x4001.jpg", "4001x4000.png", "4000x4001.png"}),
    ],
)
def test_forgotten_rule_is_found(form_set, upload, forgotten, found):
    unexpected = upload(form_set, rules(*FORM, skip=forgotten))
    assert unexpected == {f"reject/{name}" for name in found}


# TC-F-03 — other rules, own photo, a limit too low for a detailed image
def test_all_formats_with_own_photo(tmp_path, upload):
    src = tmp_path / "photo.png"
    Image.effect_noise((900, 700), 90).convert("RGBA").save(src)
    result = run(
        src, "--accept", "webp,gif,png,JPEG", "--min", "1x500", "--max", "1500x900",
        "--file-size", "100001",
    )
    assert result.returncode == 0, result.stderr
    folder = tmp_path / "photo_form_test"
    form = (("WEBP", "GIF", "PNG", "JPEG"), (1, 500), (1500, 900), 100001)
    assert upload(folder, rules(*form)) == set()
    files = {row["file"] for row in read_index(folder)}
    assert "reject/100001B_over.webp" in files
    assert "accept/100001B_exact.webp" not in files  # WebP has an even size
    assert "accept/100001B_exact.gif" in files
    assert not any("/0x" in name for name in files)


# TC-F-04 — only the formats are known
def test_accept_only(tmp_path):
    result = run("--accept", "png", "--output", tmp_path)
    assert result.returncode == 0, result.stderr
    rows = read_index(tmp_path / "sample_form_test")
    assert {row["file"] for row in rows if row["expected"] == "accept"} == {
        "accept/640x480.png", "accept/uppercase.PNG", "accept/фото (1) é.png",
    }
    assert "reject/photo.jpg" in {row["file"] for row in rows}


# TC-F-05 — an existing set is kept: its index may hold the tester's notes
def test_existing_set_is_not_overwritten(tmp_path):
    assert run("--accept", "png", cwd=tmp_path).returncode == 0
    index = tmp_path / "sample_form_test" / "index.csv"
    index.write_text("my notes")
    result = run("--accept", "png", cwd=tmp_path)
    assert result.returncode == 1
    assert "already has files" in result.stderr
    assert index.read_text() == "my notes"


# TC-F-06 — impossible limit
def test_limit_too_small(tmp_path):
    result = run("--accept", "jpg", "--file-size", "100B", cwd=tmp_path)
    assert result.returncode == 1
    assert "[FAIL] accept/640x480.jpg" in result.stderr
    names = {row["file"] for row in read_index(tmp_path / "sample_form_test")}
    assert "reject/empty.jpg" in names
    assert "accept/640x480.jpg" not in names


# TC-F-07 — wrong command line
@pytest.mark.parametrize(
    "args,message",
    [
        (["--accept", "heic"], "invalid format"),
        (["--accept", ""], "invalid format"),
        (["--min", "300x300"], "need --accept"),
        (["--accept", "jpg", "--min", "300x300,400x400"], "expected one size"),
        (["--accept", "jpg", "--min", "300x300", "--max", "400x200"], "larger than --max"),
        (["--accept", "jpg", "--sizes", "300x300"], "cannot be used"),
        (["--accept", "jpg", "."], "one image file"),
        (["--output", "out"], "give an image"),
    ],
)
def test_wrong_form_options(tmp_path, args, message):
    result = run(*args, cwd=tmp_path)
    assert result.returncode == 2
    assert message in result.stderr
    assert list(tmp_path.iterdir()) == []


# TC-F-08 — unreadable source image
def test_form_with_broken_source(tmp_path):
    src = tmp_path / "broken.jpg"
    src.write_bytes(b"x")
    result = run(src, "--accept", "jpg")
    assert result.returncode == 1
    assert "Cannot read image" in result.stderr
    assert not (tmp_path / "broken_form_test").exists()


# TC-F-09 — a photo is not needed to be large
def test_form_with_tiny_source(tmp_path):
    src = make_image(tmp_path / "tiny.jpg", 1, 1)
    result = run(src, "--accept", "gif", "--min", "500x500", "--max", "500x500")
    assert result.returncode == 0, result.stderr
    names = {row["file"] for row in read_index(tmp_path / "tiny_form_test")}
    assert {"accept/500x500.gif", "reject/499x500.gif", "reject/501x500.gif"} <= names
