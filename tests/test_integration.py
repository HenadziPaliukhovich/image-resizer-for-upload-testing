"""TC-I: Integration and scripting tests."""

import subprocess
import sys
import re
from pathlib import Path

from tests.conftest import RESIZE_SCRIPT, make_image


# TC-I-01 — run as part of a shell script
def test_runs_in_shell_script(tmp_path):
    src = tmp_path / "test.jpg"
    make_image(src, 1920, 1080)
    script = tmp_path / "run.sh"
    script.write_text(f'#!/bin/bash\n"{sys.executable}" "{RESIZE_SCRIPT}" "{src}"\n')
    script.chmod(0o755)
    result = subprocess.run(
        ["bash", str(script)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0


# TC-I-02 — exit code 1 propagates on failure
def test_exit_code_propagates_on_failure():
    result = subprocess.run(
        [sys.executable, RESIZE_SCRIPT, "/nonexistent/file.jpg"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1


# TC-I-03 — stdout is parseable
def test_stdout_parseable(tmp_path):
    src = tmp_path / "parse_test.jpg"
    make_image(src, 1920, 1080)
    result = subprocess.run(
        [sys.executable, RESIZE_SCRIPT, str(src)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    ok_pattern = re.compile(r"\[OK\] \d+x\d+\.\w+ — verified \d+x\d+")
    ok_lines = [l for l in result.stdout.splitlines() if l.startswith("[OK]")]
    assert len(ok_lines) == 4
    for line in ok_lines:
        assert ok_pattern.match(line), f"Unexpected format: {line}"
