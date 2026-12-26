"""Reports about a check: JUnit XML for CI, HTML and Markdown for people."""

import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from image_resizer.check import Result, describe

SECTIONS = {
    "failed": "Wrong decisions",
    "error": "No decision",
    "not sent": "Not sent",
    "decide": "To agree with the team",
    "passed": "As expected",
}

COUNTED = {
    "failed": "wrong",
    "error": "without a decision",
    "not sent": "not sent",
    "decide": "to agree on",
    "passed": "as expected",
}

STYLE = """
:root{color-scheme:light dark}
body{max-width:70rem;margin:2rem auto;padding:0 1rem;font:1rem/1.5 system-ui,sans-serif}
table{width:100%;table-layout:fixed;border-collapse:collapse;font-size:.9rem}
th,td{padding:.4rem .6rem;border-bottom:1px solid #8886;text-align:left;vertical-align:top}
td{overflow-wrap:anywhere}
th:nth-child(1),th:nth-child(4){width:27%}
th:nth-child(2){width:9%}
.summary{font-weight:600}
@media(max-width:640px){
thead{position:absolute;clip-path:inset(50%)}
tr,td{display:block}
tr{padding:.6rem 0;border-bottom:1px solid #8886}
td{padding:.1rem 0;border:0}
td:first-child{font-weight:600}
td:empty{display:none}
td+td::before{content:attr(data-label) ": ";opacity:.75}
}
"""


def summary(results: list[Result]) -> str:
    counts = Counter(result.verdict for result in results)
    parts = [f"{counts[verdict]} {text}" for verdict, text in COUNTED.items()
             if counts[verdict]]
    return f"{len(results)} files: {', '.join(parts)}"


def readable(when: str) -> str:
    return f"{when[:10]} {when[11:16]} UTC"


def grouped(results: list[Result]):
    for verdict, title in SECTIONS.items():
        group = [result for result in results if result.verdict == verdict]
        if group:
            yield title, group


def cells(result: Result) -> tuple[str, ...]:
    got = "" if result.verdict == "not sent" else describe(result)
    answer = result.answer if result.verdict in ("failed", "decide") else ""
    return result.file, result.expected, got, result.reason, answer


COLUMNS = ("File", "Expected", "Form", "What is tested", "Answer")


def html_report(results: list[Result], url: str, when: str) -> str:
    parts = [
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>Upload form check</title>\n<style>{STYLE}</style>\n</head>\n<body>\n"
        f"<h1>Upload form check</h1>\n<p>{escape(url)}<br>{readable(when)}</p>\n"
        f'<p class="summary">{summary(results)}</p>\n'
    ]
    for title, group in grouped(results):
        parts.append(f'<h2>{title} ({len(group)})</h2>\n<table>\n<thead><tr>')
        parts += [f'<th scope="col">{column}</th>' for column in COLUMNS]
        parts.append("</tr></thead>\n<tbody>\n")
        for result in group:
            row = "".join(
                f'<td data-label="{column}">{escape(cell)}</td>'
                for column, cell in zip(COLUMNS, cells(result))
            )
            parts.append(f"<tr>{row}</tr>\n")
        parts.append("</tbody></table>\n")
    return "".join(parts) + "</body>\n</html>\n"


def markdown_text(text: str) -> str:
    # One line: a line break from an edited index would end the table
    return re.sub(r"([\\`*_{}\[\]<>#|~&])", r"\\\1", " ".join(text.split()))


def markdown_report(results: list[Result], url: str, when: str) -> str:
    lines = ["# Upload form check", "", f"{markdown_text(url)}, {readable(when)}", "",
             f"**{summary(results)}**"]
    for title, group in grouped(results):
        lines += ["", f"## {title} ({len(group)})", "",
                  f"| {' | '.join(COLUMNS)} |", "|---" * len(COLUMNS) + "|"]
        lines += [f"| {' | '.join(map(markdown_text, cells(result)))} |" for result in group]
    return "\n".join(lines) + "\n"


def junit_report(results: list[Result], url: str, when: str) -> str:
    counts = Counter(result.verdict for result in results)
    suite = ET.Element("testsuite", {
        "name": "upload form",
        "tests": str(len(results)),
        "failures": str(counts["failed"]),
        "errors": str(counts["error"]),
        "skipped": str(counts["decide"] + counts["not sent"]),
        "time": f"{sum(result.seconds for result in results):.3f}",
        "timestamp": when,
    })
    ET.SubElement(ET.SubElement(suite, "properties"), "property", name="url", value=url)
    for result in results:
        case = ET.SubElement(suite, "testcase", {
            "classname": f"upload.{result.expected}",
            "name": f"{result.file}: {result.reason}",
            "time": f"{result.seconds:.3f}",
        })
        tag = {"failed": "failure", "error": "error"}.get(result.verdict)
        if tag:
            ET.SubElement(case, tag, message=describe(result)).text = result.answer
        elif result.verdict != "passed":
            message = "not sent" if result.verdict == "not sent" else (
                f"to decide, the form {describe(result)}")
            ET.SubElement(case, "skipped", message=message)
    ET.indent(suite)
    text = ET.tostring(suite, encoding="unicode")
    # Characters that XML does not allow, from the answer of the server
    text = re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "\ufffd", text)
    return f'<?xml version="1.0" encoding="utf-8"?>\n{text}\n'


WRITERS = {
    ".xml": junit_report,
    ".html": html_report,
    ".md": markdown_report,
}


def write_report(path: Path, results: list[Result], url: str) -> None:
    when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    content = WRITERS[path.suffix.lower()](results, url, when)
    path.write_text(content, encoding="utf-8", newline="\n")
