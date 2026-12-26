"""Rules of one form saved in a TOML file, to repeat the same set."""

import json
import tomllib
from pathlib import Path

RULE_KEYS = {"accept", "min", "max", "file-size", "full", "image", "expect", "upload"}
UPLOAD_KEYS = {
    "url", "field", "form", "header", "accepted-status", "rejected-status",
    "rejected-text", "delay", "timeout",
}
PAIR_KEYS = {"form": "=", "header": ": "}


class ProfileError(Exception):
    """The profile cannot be used; the message is for the user."""


def load_profile(path: Path) -> dict:
    """Read the profile and refuse keys that would be silently ignored."""
    try:
        with open(path, "rb") as f:
            profile = tomllib.load(f)
    except (OSError, ValueError) as e:
        raise ProfileError(f"cannot read profile {path}: {e}") from e

    for name, keys, known in (
        ("", profile, RULE_KEYS),
        ("[upload] ", profile.get("upload", {}), UPLOAD_KEYS),
    ):
        if not isinstance(keys, dict):
            raise ProfileError(f"{path}: upload must be a table, [upload]")
        unknown = sorted(keys.keys() - known)
        if unknown:
            raise ProfileError(
                f"{path}: unknown {name}key: {', '.join(unknown)} "
                f"(known: {', '.join(sorted(known))})"
            )
    if "accept" not in profile:
        raise ProfileError(f"{path}: accept is missing, e.g. accept = [\"jpg\", \"png\"]")

    expect = profile.get("expect", {})
    if not isinstance(expect, dict) or any(
        value not in ("accept", "reject", "decide") for value in expect.values()
    ):
        raise ProfileError(f"{path}: values in [expect] must be accept, reject or decide")
    return profile


def option_list(keys: dict, path: Path) -> list[str]:
    """Return the settings as command line options, which are then checked as usual."""
    options = []
    for key, value in keys.items():
        if key in ("expect", "upload", "image"):
            continue
        if key == "full":
            if not isinstance(value, bool):
                raise ProfileError(f"{path}: full must be true or false")
            options.append("--full" if value else "--no-full")
        elif key in PAIR_KEYS:
            if not isinstance(value, dict):
                raise ProfileError(f"{path}: {key} must be a table, [upload.{key}]")
            options += [f"--{key}={name}{PAIR_KEYS[key]}{text}" for name, text in value.items()]
        elif isinstance(value, list):
            options.append(f"--{key}={','.join(map(str, value))}")
        elif isinstance(value, (str, int, float)) and not isinstance(value, bool):
            options.append(f"--{key}={value}")
        else:
            raise ProfileError(f"{path}: {key} has a wrong value")
    return options


def save_profile(path: Path, settings: dict) -> None:
    """Write the settings of a set; an existing file is not replaced."""
    lines = [
        f"{key} = {json.dumps(value, ensure_ascii=False)}"  # also valid TOML for these types
        for key, value in settings.items()
        if value
    ]
    lines += [
        "",
        "# Results agreed by the team for single files, by file name:",
        "# [expect]",
        '# "png_renamed.jpg" = "reject"',
        "",
        "# Where `image-resizer check` uploads the files. Keep passwords and tokens",
        "# in environment variables:",
        "# [upload]",
        '# url = "https://staging.example.com/upload"',
        '# field = "file"',
        "# [upload.header]",
        '# Authorization = "Bearer ${UPLOAD_TOKEN}"',
    ]
    try:
        with open(path, "x", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except FileExistsError as e:
        raise ProfileError(f"{path} already exists") from e
    except OSError as e:
        raise ProfileError(f"cannot write {path}: {e}") from e
