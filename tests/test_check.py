"""TC-C: Uploading a set to a form and reporting its answers."""

import os
import re
import signal
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from http.server import ThreadingHTTPServer

import pytest

from tests.conftest import RESIZE_SCRIPT
from tests.test_form import FORM, UploadForm, rules

RULES = ("--accept", "jpg,png", "--min", "300x300", "--max", "4000x4000", "--file-size", "5MB")


def run(*args, cwd=None, **env):
    return subprocess.run(
        [sys.executable, RESIZE_SCRIPT, *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", cwd=cwd,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", **env},
    )


class RecordingForm(UploadForm):
    def do_POST(self):
        self.server.requests.append((time.monotonic(), self.path, dict(self.headers)))
        answer = self.server.answer
        if not answer:
            super().do_POST()
            return
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.bodies.append(body)
        status, headers, text = answer(len(self.server.requests), body)
        self.send_response(status)
        for header in headers:
            self.send_header(*header)
        self.end_headers()
        self.wfile.write(text if isinstance(text, bytes) else text.encode())


@pytest.fixture
def form():
    """A local form; answer replaces its rules with a function."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), RecordingForm)
    server.requests, server.bodies, server.answer = [], [], None
    server.problem = rules(*FORM)
    server.url = f"http://127.0.0.1:{server.server_port}/upload"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def small_set(tmp_path_factory):
    folder = tmp_path_factory.mktemp("check")
    assert run("--accept", "jpg", cwd=folder).returncode == 0
    return folder / "sample_form_test"


# TC-C-01 — a form that follows its rules
def test_correct_form_passes(form, tmp_path):
    report = tmp_path / "junit.xml"
    result = run("check", *RULES, "--url", form.url, "--delay", 0, "--report", report)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "40 files: 1 to agree on, 39 as expected" in result.stdout
    assert "allowed to test" in result.stderr
    assert len(form.requests) == 40
    suite = ET.parse(report).getroot()
    assert (suite.get("tests"), suite.get("failures"), suite.get("errors")) == ("40", "0", "0")


# TC-C-02 — a form without one check
def test_forgotten_rule_is_reported(form, tmp_path):
    form.problem = rules(*FORM, skip="content")
    reports = [tmp_path / f"report.{ext}" for ext in ("xml", "html", "md")]
    options = [part for path in reports for part in ("--report", path)]
    result = run("check", *RULES, "--url", form.url + "?token=secret", "--delay", 0, *options)
    assert result.returncode == 1
    failed = re.findall(r"\[FAIL\] (\S+)", result.stdout)
    assert failed == ["reject/bmp_renamed.jpg", "reject/bmp_renamed.png"]

    failures = ET.parse(reports[0]).findall(".//testcase[failure]")
    assert [case.get("name").split(":")[0] for case in failures] == failed
    assert failures[0].find("failure").get("message") == "accepted, must reject (HTTP 201)"
    for path in reports:
        text = path.read_text(encoding="utf-8")
        assert "BMP image renamed to .jpg" in text
        assert "secret" not in text
    assert "secret" not in result.stdout + result.stderr
    assert form.requests[0][1] == "/upload?token=secret"


# TC-C-03 — an answer cannot break or script the reports
def test_answers_are_escaped(form, small_set, tmp_path):
    form.answer = lambda number, body: (200, [], "<script>alert(1)</script> | ]]> \x00\x1b[0m")
    reports = [tmp_path / f"report.{ext}" for ext in ("xml", "html", "md")]
    options = [part for path in reports for part in ("--report", path)]
    assert run("check", small_set, "--url", form.url, "--delay", 0, *options).returncode == 1
    ET.parse(reports[0])
    assert "<script>" not in reports[1].read_text(encoding="utf-8")
    assert "<script>" not in reports[2].read_text(encoding="utf-8")


# the server explains why it cannot decide
def test_reports_show_what_a_failing_server_says(form, small_set, tmp_path):
    form.answer = lambda number, body: (
        403, [], "CSRF token missing, got Bearer top-secret-1 at /upload?key=query%2Dsecret (query-secret), form-secret")
    reports = [tmp_path / f"report.{ext}" for ext in ("xml", "html", "md")]
    options = [part for path in reports for part in ("--report", path)]
    result = run(
        "check", small_set, "--url", form.url + "?key=query%2Dsecret", *options, "--form", "a=form-secret",
        "--header", "Authorization: Bearer top-secret-1",
    )
    assert result.returncode == 1
    assert "HTTP 403 is neither" in result.stdout
    for path in reports:
        text = path.read_text(encoding="utf-8")
        assert "HTTP 403 is neither" in text
        assert "CSRF token missing" in text
        assert "top-secret-1" not in text
        assert not re.search("query-secret|query%2Dsecret|form-secret", text)


def test_answer_that_repeats_the_request(form, small_set, tmp_path):
    form.answer = lambda number, body: (200, [], '{"Authorization": "Bearer top-secret-1"}')
    report = tmp_path / "report.html"
    result = run(
        "check", small_set, "--url", form.url, "--delay", 0, "--report", report,
        "--header", "Authorization: Bearer ${TOKEN}", TOKEN="top-secret-1",
    )
    assert result.returncode == 1
    text = report.read_text(encoding="utf-8")
    assert "Bearer ***" in text
    assert "top-secret-1" not in text


def test_line_break_in_an_edited_index_keeps_the_table(form, tmp_path):
    (tmp_path / "a.jpg").write_bytes(b"x")
    (tmp_path / "index.csv").write_text('file,expected,reason\na.jpg,reject,"one\ntwo"\n')
    form.answer = lambda number, body: (422, [], "")
    report = tmp_path / "report.md"
    assert run("check", tmp_path, "--url", form.url, "--report", report).returncode == 0
    assert "| one two |" in report.read_text(encoding="utf-8")


# TC-C-04 — what is sent
def test_request_is_like_from_a_browser(form, small_set):
    form.answer = lambda number, body: (200, [], "")
    result = run(
        "check", small_set, "--url", form.url, "--field", "avatar", "--delay", 0,
        "--form", "csrf=a=b", "--header", "Authorization: Bearer ${UPLOAD_TOKEN}",
        "--header", "User-Agent: QA", UPLOAD_TOKEN="t0ken",
    )
    headers = form.requests[0][2]
    assert headers["Authorization"] == "Bearer t0ken"
    assert headers["User-Agent"] == "QA"
    assert b'name="csrf"\r\n\r\na=b\r\n' in form.bodies[0]
    assert b'name="avatar"; filename="640x480.jpg"\r\nContent-Type: image/jpeg\r\n\r\n\xff\xd8' in (
        form.bodies[0]
    )
    assert any('filename="фото (1) é.jpg"'.encode() in body for body in form.bodies)
    assert "t0ken" not in result.stdout + result.stderr


def test_variable_that_is_not_set(form, small_set):
    result = run("check", small_set, "--url", form.url, "--header", "X: ${NO_SUCH_VARIABLE}")
    assert result.returncode == 2
    assert "NO_SUCH_VARIABLE is not set" in result.stderr
    assert not form.requests


# TC-C-05 — forms with other answers
def test_form_that_always_answers_200(form, small_set):
    def answer(number, body):
        name = re.search(rb'filename="(.+?)"', body)[1].decode()
        problem = rules(("JPEG",), (1, 1), (9999, 9999), 10**9)(
            name, body.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
        )
        return 200, [], '{"error": "bad file"}' if problem else "{}"

    form.answer = answer
    result = run(
        "check", small_set, "--url", form.url, "--delay", 0, "--rejected-text", '"error"'
    )
    assert result.returncode == 0, result.stdout


def test_form_that_redirects(form, small_set):
    form.answer = lambda number, body: (302, [("Location", "/elsewhere")], "")
    result = run("check", small_set, "--url", form.url, "--delay", 0, "--accepted-status", "302")
    assert "[OK] accept/640x480.jpg — accepted (HTTP 302)" in result.stdout
    assert {path for _, path, _ in form.requests} == {"/upload"}


def test_rejected_text_in_another_encoding(form, small_set):
    text = "Файл не принят"
    form.answer = lambda number, body: (
        200, [("Content-Type", "text/html; charset=windows-1251")], text.encode("cp1251"))
    result = run(
        "check", small_set, "--url", form.url, "--delay", 0, "--rejected-text", text)
    assert "[OK] reject/empty.jpg" in result.stdout


# TC-C-06 — an answer that is not a decision is never a pass
@pytest.mark.parametrize("status", [302, 401, 404, 500])
def test_stops_when_the_first_answer_is_not_a_decision(form, small_set, status):
    form.answer = lambda number, body: (status, [], "")
    result = run("check", small_set, "--url", form.url)
    assert result.returncode == 1
    assert f"HTTP {status} is neither" in result.stdout
    assert "1 without a decision, 16 not sent" in result.stdout
    assert len(form.requests) == 1


def test_server_error_on_a_bad_file(form, small_set):
    def answer(number, body):
        return (500 if b'filename="truncated.jpg"' in body else 200), [], ""

    form.answer = answer
    result = run("check", small_set, "--url", form.url, "--delay", 0)
    assert result.returncode == 1
    assert "[ERROR] reject/truncated.jpg — HTTP 500" in result.stdout
    assert len(form.requests) == 17


def test_warns_when_every_file_is_rejected(form, small_set):
    form.answer = lambda number, body: (422, [], "file is required")
    result = run("check", small_set, "--url", form.url, "--delay", 0)
    assert result.returncode == 1
    assert "accepted none of the good files" in result.stderr


def test_no_server(small_set):
    result = run("check", small_set, "--url", "http://127.0.0.1:1/")
    assert result.returncode == 1
    assert "no answer" in result.stdout
    assert "Traceback" not in result.stderr


def test_server_that_never_answers(form, small_set):
    form.answer = lambda number, body: time.sleep(3) or (200, [], "")
    result = run("check", small_set, "--url", form.url, "--timeout", "0.5")
    assert result.returncode == 1
    assert "no answer: timed out" in result.stdout


# TC-C-07 — a server that refuses a large file before reading it
def test_answer_before_the_whole_file_is_sent(form, tmp_path):
    (tmp_path / "set" / "reject").mkdir(parents=True)
    (tmp_path / "set" / "reject" / "large.jpg").write_bytes(bytes(30 * 1024 * 1024))
    (tmp_path / "set" / "index.csv").write_text("file,expected\nreject/large.jpg,reject\n")

    class Early(RecordingForm):
        def do_POST(self):
            self.send_response(413)
            self.send_header("Content-Length", "0")
            self.end_headers()
            self.wfile.flush()
            self.connection.shutdown(1)
            time.sleep(1)
            self.close_connection = True

    form.RequestHandlerClass = Early
    result = run("check", tmp_path / "set", "--url", form.url, "--timeout", 10)
    assert result.returncode == 0, result.stdout + result.stderr


def test_early_answer_without_closing_the_connection(form, tmp_path):
    (tmp_path / "large.jpg").write_bytes(bytes(30 * 1024 * 1024))
    (tmp_path / "index.csv").write_text("file,expected\nlarge.jpg,reject\n")
    done = threading.Event()

    class Early(RecordingForm):
        def do_POST(self):
            self.send_response(413)
            self.send_header("Content-Length", "0")
            self.end_headers()
            done.wait(20)
            self.close_connection = True

    form.RequestHandlerClass = Early
    result = run("check", tmp_path, "--url", form.url, "--timeout", 1)
    done.set()
    assert result.returncode == 0, result.stdout + result.stderr


# TC-C-08 — a limit on the number of requests
def test_waits_when_the_server_asks_to(form, small_set):
    form.answer = lambda number, body: (
        (429, [("Retry-After", "1")], "") if number == 3 else (200, [], "")
    )
    run("check", small_set, "--url", form.url, "--delay", 0)
    times = [moment for moment, *_ in form.requests]
    assert len(times) == 18
    assert times[3] - times[2] >= 1


# TC-C-09 — the index after editing in a spreadsheet
def test_edited_index(form, tmp_path):
    assert run("--accept", "jpg,png", cwd=tmp_path).returncode == 0
    folder = tmp_path / "sample_form_test"
    index = folder / "index.csv"
    text = index.read_text(encoding="utf-8-sig")
    text = text.replace("decide/png_renamed.jpg,decide", "decide/png_renamed.jpg,Reject")
    index.write_text(text.replace(",", ";"), encoding="utf-8-sig")
    result = run("check", folder, "--url", form.url, "--delay", 0)
    assert result.returncode == 1
    assert "[FAIL] decide/png_renamed.jpg — accepted, must reject" in result.stdout
    assert "22 files: 1 wrong, 21 as expected" in result.stdout


@pytest.mark.parametrize(
    "text,message",
    [
        (None, "has no index.csv"),
        ("name\nx\n", "must have the columns"),
        ("file,expected\n../secret.txt,accept\n", "no such file in the folder"),
        ("file,expected\nmissing.jpg,accept\n", "no such file in the folder"),
        ("file,expected\na.jpg,maybe\n", "must be accept, reject, decide"),
        ("file,expected\n", "lists no files"),
    ],
)
def test_wrong_folder(form, tmp_path, text, message):
    (tmp_path / "secret.txt").write_text("x")
    folder = tmp_path / "set"
    folder.mkdir()
    (folder / "a.jpg").write_bytes(b"x")
    if text:
        (folder / "index.csv").write_text(text)
    result = run("check", folder, "--url", form.url)
    assert result.returncode == 2
    assert message in result.stderr
    assert not form.requests


# TC-C-10 — wrong command line
@pytest.mark.parametrize(
    "args,message",
    [
        (["set"], "--url is missing"),
        (["--url", "http://localhost/"], "give a folder"),
        (["set", "--url", "localhost:8000/upload"], "invalid address"),
        (["set", "--url", "file:///etc/passwd"], "invalid address"),
        (["set", "--url", "http://me:pw@localhost/"], "must not contain a password"),
        (["set", "--url", "http://localhost/", "--header", "no colon"], "invalid header"),
        (["set", "--url", "http://localhost/", "--header", "Content-Type: x"], "set by the check"),
        (["set", "--url", "http://localhost/", "--form", "x"], "invalid form field"),
        (["set", "--url", "http://localhost/", "--accepted-status", "20x"], "invalid status"),
        (["set", "--url", "http://localhost/", "--accepted-status", "400"], "same status"),
        (["set", "--url", "http://localhost/", "--report", "a.pdf"], "must end with"),
        (["set", "--url", "http://localhost/", "--report", "no/a.md"], "no such folder"),
        (["set", "--url", "http://localhost/", "--delay", "-1"], "invalid number"),
        (["set", "--url", "http://localhost/", "--timeout", "0"], "more than 0"),
    ],
)
def test_wrong_check_options(tmp_path, args, message):
    result = run("check", *args, cwd=tmp_path)
    assert result.returncode == 2
    assert message in result.stderr


@pytest.mark.parametrize(
    "args",
    [
        ["--url", "http://localhost/", "--header", "Authorization Bearer top-secret"],
        ["--url", "http://me:top-secret@localhost:99999/"],
        ["--url", "http://localhost:x/?token=top-secret"],
    ],
)
def test_wrong_options_do_not_print_secrets(tmp_path, args):
    result = run("check", "set", *args, cwd=tmp_path)
    assert result.returncode == 2
    assert "top-secret" not in result.stderr


# TC-C-11 — one profile for the rules and for the address
def test_profile_with_upload(form, tmp_path):
    (tmp_path / "avatar.toml").write_text(
        'accept = ["jpg", "png"]\nmin = "300x300"\nmax = "4000x4000"\nfile-size = "5MB"\n'
        '[expect]\n"png_renamed.jpg" = "accept"\n'
        f'[upload]\nurl = "{form.url}"\nfield = "avatar"\ndelay = 0\nrejected-status = "422"\n'
        '[upload.header]\nX-Test = "${WHO}"\n[upload.form]\nkind = "photo"\n'
    )
    result = run("check", "--profile", "avatar.toml", cwd=tmp_path, WHO="qa")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "40 files: 40 as expected" in result.stdout
    assert form.requests[0][2]["X-Test"] == "qa"
    assert [path.name for path in tmp_path.iterdir()] == ["avatar.toml"]


# TC-C-12 — Ctrl+C still gives the report
@pytest.mark.skipif(sys.platform == "win32", reason="no SIGINT for a child process")
def test_interrupted_check_writes_the_report(form, small_set, tmp_path):
    form.answer = lambda number, body: (200, [], "")
    report = tmp_path / "report.xml"
    process = subprocess.Popen(
        [sys.executable, RESIZE_SCRIPT, "check", small_set, "--url", form.url,
         "--delay", "30", "--report", report],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    assert "[OK]" in process.stdout.readline()
    process.send_signal(signal.SIGINT)
    process.communicate(timeout=10)
    assert process.returncode == 1
    assert ET.parse(report).getroot().get("skipped") == "16"


# TC-C-13 — through a company proxy
def test_proxy(form, small_set):
    form.answer = lambda number, body: (200, [], "")
    proxy = f"http://127.0.0.1:{form.server_port}"
    run(
        "check", small_set, "--url", "http://form.invalid/upload", "--delay", 0,
        http_proxy=proxy, no_proxy="", NO_PROXY="",
    )
    assert form.requests[0][1] == "http://form.invalid/upload"
    assert form.requests[0][2]["Host"] == "form.invalid"
    # another computer gets at least a short pause
    assert form.requests[5][0] - form.requests[0][0] >= 0.5


def test_server_that_is_not_http(small_set):
    """A server that speaks something else than HTTP."""
    import socket

    with socket.create_server(("127.0.0.1", 0)) as server:
        def talk():
            connection, _ = server.accept()
            connection.recv(1024)
            connection.sendall(b"220 mail.example.com ESMTP\r\n")
            time.sleep(0.5)
            connection.close()

        threading.Thread(target=talk, daemon=True).start()
        result = run("check", small_set, "--url", f"http://127.0.0.1:{server.getsockname()[1]}/")
    assert result.returncode == 1
    assert "[ERROR]" in result.stdout
    assert "Traceback" not in result.stderr
