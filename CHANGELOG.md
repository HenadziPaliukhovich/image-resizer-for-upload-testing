# Changelog

Versions follow [Semantic Versioning](https://semver.org).

## 1.1.0 (2026-12-26)

Added:

- `image-resizer check`: uploads a set to your form, compares its answers with the expected results and writes JUnit XML, HTML and Markdown reports
- `--full`: difficult names and less usual images in the set (CMYK, 16-bit, transparent, animated, EXIF orientation, GPS location, 10000×10000 px in a 12 KB file)
- `--accept` takes `avif`, `heic` (with the `heic` extra) and `svg`; `--format` takes `avif`; HEIC and AVIF photos can be a source
- `--save-profile` and `--profile`: the rules of a form in a TOML file, with the results agreed by the team
- `--version`

Changed:

- Python 3.11 or newer is needed instead of 3.10, and Pillow 13 or newer: older Pillow versions have known vulnerabilities
- The code is the package `image_resizer`; `python resize.py` still works from the source
- The same rules now give byte-for-byte the same set; before, the PDF file had the current time inside
- `check` as the first word is a command; a source file or folder with this name is `./check`
- Large file size limits need about half the memory

## 1.0.0 (2026-12-25)

- Resizing to exact dimensions, `--sizes`, `--format`, `--output`, several files and folders
- `--file-size`: images just under, exactly at and just over a limit
- `--accept`, `--min`, `--max`: a set of files for one upload form with expected results
- Installs as the `image-resizer` command
