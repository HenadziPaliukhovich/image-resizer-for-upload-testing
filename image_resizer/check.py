"""Uploading a set of files to a form and comparing its answers with the index."""

import csv
import http.client
import io
import os
import re
import secrets
import ssl
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from image_resizer import __version__
from image_resizer.form_set import EXPECTATIONS

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
MIN_REMOTE_DELAY = 0.1  # seconds between uploads to another computer
MAX_RETRY_AFTER = 60
MAX_ANSWER = 1024 * 1024
BLOCK = 64 * 1024
MAX_ERRORS_IN_A_ROW = 5
MIN_SECRET = 8  # shorter words of a header are not looked for in the answers

# What browsers send for these extensions, on every system
CONTENT_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif",
    ".heic": "image/heic", ".svg": "image/svg+xml", ".bmp": "image/bmp",
    ".tiff": "image/tiff", ".pdf": "application/pdf", ".txt": "text/plain",
}


class CheckError(Exception):
    """The check cannot start; the message is for the user."""


@dataclass
class Target:
    """The form and how to understand its answers."""

    url: str
    file_field: str = "file"
    form: list[tuple[str, str]] = field(default_factory=list)
    headers: list[tuple[str, str]] = field(default_factory=list)
    accepted: set[int] = field(default_factory=lambda: set(range(200, 300)))
    rejected: set[int] = field(default_factory=lambda: {400, 413, 415, 422})
    rejected_text: str | None = None
    delay: float = 0.5
    timeout: float = 60

    def __post_init__(self):
        self.parts = urlsplit(self.url)
        self.host = self.parts.hostname
        self.path = self.parts.path or "/"
        if self.parts.query:
            self.path += f"?{self.parts.query}"

    @property
    def is_local(self) -> bool:
        return self.host in LOCAL_HOSTS

    @property
    def public_url(self) -> str:
        """The address without the query, which can hold a token."""
        return f"{self.parts.scheme}://{self.parts.netloc}{self.parts.path}"


@dataclass
class Result:
    file: str
    expected: str
    reason: str
    # passed, failed: the form decided; error: it did not; decide: no rule for it;
    # not sent: the check stopped before this file
    verdict: str = "not sent"
    decision: str = ""  # accept or reject
    status: int | None = None
    seconds: float = 0
    problem: str = ""  # why there is no decision
    answer: str = ""  # start of an unexpected answer


def read_index(folder: Path) -> list[Result]:
    """Read the files and expected results, also after editing in a spreadsheet."""
    path = folder / "index.csv"
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError as e:
        raise CheckError(f"{folder} has no index.csv, create a set with --accept") from e
    except (OSError, ValueError) as e:
        raise CheckError(f"cannot read {path}: {e}") from e

    delimiter = ";" if ";" in text.partition("\n")[0] else ","
    rows = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not {"file", "expected"} <= set(rows.fieldnames or ()):
        raise CheckError(f"{path} must have the columns file and expected")
    results = []
    root = folder.resolve()
    for row in rows:
        name, expected = row["file"], (row["expected"] or "").strip().lower()
        if expected not in EXPECTATIONS:
            raise CheckError(f"{path}: {name} is expected to '{expected}', "
                             f"must be {', '.join(EXPECTATIONS)}")
        file_path = (folder / name).resolve()
        if not file_path.is_relative_to(root) or not file_path.is_file():
            raise CheckError(f"{path}: no such file in the folder: {name}")
        results.append(Result(name, expected, row.get("reason") or ""))
    if not results:
        raise CheckError(f"{path} lists no files")
    return results


def connect(target: Target) -> tuple[http.client.HTTPConnection, str]:
    """Return a connection and the request path, through a proxy if one is configured."""
    scheme, port = target.parts.scheme, target.parts.port
    path = target.path
    proxy = urllib.request.getproxies().get(scheme)
    if target.is_local or urllib.request.proxy_bypass(target.parts.netloc.rpartition("@")[2]):
        proxy = None

    host = target.host
    if proxy:
        proxy_parts = urlsplit(proxy if "://" in proxy else f"http://{proxy}")
        if proxy_parts.username:
            raise CheckError("a proxy with a user name is not supported")
        host, port = proxy_parts.hostname, proxy_parts.port or 8080
    if scheme == "https":
        connection = http.client.HTTPSConnection(
            host, port, timeout=target.timeout, context=ssl.create_default_context()
        )
        if proxy:
            connection.set_tunnel(target.host, target.parts.port or 443)
    else:
        connection = http.client.HTTPConnection(host, port, timeout=target.timeout)
        if proxy:
            path = f"http://{target.parts.netloc}{path}"
    return connection, path


def quoted(name: str) -> str:
    """Escape a field or file name for a multipart header the way browsers do."""
    return name.replace("\r", "%0D").replace("\n", "%0A").replace('"', "%22")


def decode(body: bytes, charset: str | None) -> str:
    try:
        return body.decode(charset or "utf-8", "replace")
    except LookupError:  # a charset that does not exist
        return body.decode("utf-8", "replace")


def without_secrets(target: Target, text: str) -> str:
    """Hide the values of headers, fields and the query if the server repeats them."""
    query = target.parts.query
    values = [value for _, value in target.headers + target.form + parse_qsl(query)]
    values += [part.partition("=")[2] or part for part in query.split("&")]
    for value in values:
        for word in value.split():
            if len(word) >= MIN_SECRET:
                text = text.replace(word, "***")
    return text


def upload(target: Target, path: Path) -> tuple[int, str, str | None]:
    """Send one file as a browser does. Return status, start of the body and Retry-After."""
    boundary = f"----image-resizer-{secrets.token_hex(16)}"
    head = "".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{quoted(name)}"\r\n\r\n'
        f"{value}\r\n"
        for name, value in target.form
    )
    content_type = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
    head += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="{quoted(target.file_field)}"; '
        f'filename="{quoted(path.name)}"\r\nContent-Type: {content_type}\r\n\r\n'
    )
    start, end = head.encode(), f"\r\n--{boundary}--\r\n".encode()

    connection, request_path = connect(target)
    try:
        connection.putrequest("POST", request_path, skip_host=True)
        netloc = target.parts.netloc
        headers = {
            "host": ("Host", netloc),
            "user-agent": ("User-Agent", f"image-resizer/{__version__}"),
            "accept": ("Accept", "*/*"),
        }
        headers |= {name.lower(): (name, value) for name, value in target.headers}
        for name, value in headers.values():
            connection.putheader(name, value.encode())
        connection.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
        connection.putheader("Content-Length", str(len(start) + path.stat().st_size + len(end)))
        connection.endheaders()
        try:
            connection.send(start)
            with open(path, "rb") as f:
                while block := f.read(BLOCK):
                    connection.send(block)
            connection.send(end)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, ssl.SSLError):
            pass  # a server may answer "too large" and not read the rest of the file
        response = connection.getresponse()
        body = decode(response.read(MAX_ANSWER), response.headers.get_content_charset())
        return response.status, body, response.getheader("Retry-After")
    finally:
        connection.close()


def judge(target: Target, result: Result, status: int, body: str) -> None:
    """Fill in the decision of the form and the verdict."""
    result.status = status
    if target.rejected_text and status in target.accepted | target.rejected:
        rejected = target.rejected_text in body
        result.decision = "reject" if rejected or status in target.rejected else "accept"
    elif status in target.accepted:
        result.decision = "accept"
    elif status in target.rejected:
        result.decision = "reject"
    else:
        result.verdict = "error"
        result.problem = f"HTTP {status} is neither an accepted nor a rejected status"
    if result.expected == "decide" and result.decision:
        result.verdict = "decide"
    elif result.decision:
        result.verdict = "passed" if result.decision == result.expected else "failed"
    if result.verdict != "passed":
        result.answer = re.sub(
            r"\s+", " ", without_secrets(target, body)[:2000]
        ).strip()[:200]


def upload_and_judge(target: Target, folder: Path, result: Result) -> None:
    started = time.monotonic()
    try:
        status, body, retry_after = upload(target, folder / result.file)
        if status == 429 and 429 not in target.accepted | target.rejected:
            seconds = int(retry_after) if (retry_after or "").isascii() and (
                retry_after or "").isdigit() else 5
            if seconds <= MAX_RETRY_AFTER:
                time.sleep(seconds)
                started = time.monotonic()
                status, body, _ = upload(target, folder / result.file)
    except (OSError, http.client.HTTPException) as e:
        result.verdict = "error"
        result.problem = f"no answer: {e or type(e).__name__}"
    else:
        judge(target, result, status, body)
    result.seconds = time.monotonic() - started


LABELS = {"passed": "OK", "failed": "FAIL", "error": "ERROR", "decide": "DECIDE"}


def describe(result: Result) -> str:
    if result.verdict == "error":
        return result.problem
    text = f"{result.decision}ed"
    if result.verdict == "failed":
        text += f", must {result.expected}"
    return f"{text} (HTTP {result.status})"


def run_check(target: Target, folder: Path, results: list[Result]) -> bool:
    """Upload the files one by one. Return False if the check was interrupted."""
    print(
        f"Uploading {len(results)} files to {target.public_url}, one at a time.\n"
        "Accepted files stay on that server. Check only systems that you own or are "
        "allowed to test.\n",
        file=sys.stderr,
    )
    errors = 0
    decided = False
    try:
        for index, result in enumerate(results):
            if index:
                time.sleep(target.delay)
            upload_and_judge(target, folder, result)
            line = f"[{LABELS[result.verdict]}] {result.file} — {describe(result)}"
            if result.verdict in ("failed", "decide"):
                line += f": {result.reason}"
            print(line, flush=True)

            if result.verdict != "error":
                errors = 0
                decided = True
                continue
            errors += 1
            if not decided or errors == MAX_ERRORS_IN_A_ROW:
                print(
                    "ERROR: Stopped, the form does not answer as expected. Check the "
                    "address, the headers and --accepted-status, --rejected-status",
                    file=sys.stderr,
                )
                break
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return False
    to_accept = [r for r in results if r.expected == "accept" and r.decision]
    if to_accept and not any(r.decision == "accept" for r in to_accept):
        print(
            "ERROR: The form accepted none of the good files, so the rejections prove "
            "nothing. Check --field, --form and the headers",
            file=sys.stderr,
        )
    return True


def expand_variables(value: str) -> str:
    """Replace ${NAME} with the environment variable."""
    def replace(match):
        try:
            return os.environ[match[1]]
        except KeyError:
            raise CheckError(f"environment variable {match[1]} is not set") from None
    return re.sub(r"\$\{(\w+)\}", replace, value)
