# Acceptance Report — Image Resizer for Upload Testing

> Date: 2026-08-05  
> Updated: 2026-12-26 — several inputs, options, the upload form set, profiles and the check of a form added, checked by automated tests; the sign-off below is from the first version  
> Reviewer: HenadziPaliukhovich  
> Repo: https://github.com/HenadziPaliukhovich/image-resizer-for-upload-testing

---

## Acceptance Criteria Checklist

### Functional Requirements

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| F-01 | Tool accepts one or more image files or folders per run (was: exactly one file) | ✅ PASS | TC-O-01..04, TC-N-07, TC-N-08 |
| F-02 | Input provided as CLI argument | ✅ PASS | `parse_args()`; TC-P-18, TC-P-19 |
| F-03 | Supports JPG and PNG as minimum | ✅ PASS | TC-P-01, TC-P-02, TC-P-12; other formats: see README |
| F-04 | Non-existent path → error, other inputs continue | ✅ PASS | TC-N-01 |
| F-05 | Folder without images → error (was: any directory is an error) | ✅ PASS | TC-N-02 |
| F-06 | Output subfolder `<name>_resized` next to source | ✅ PASS | TC-P-10, TC-P-11 |
| F-07 | Generates exactly 4 output files by default | ✅ PASS | TC-P-09 |
| F-08 | Output: 1920×1080 | ✅ PASS | TC-P-05 |
| F-09 | Output: 1280×720 | ✅ PASS | TC-P-06 |
| F-10 | Output: 800×600 | ✅ PASS | TC-P-07 |
| F-11 | Output: 400×300 | ✅ PASS | TC-P-08 |
| F-12 | Files named `<W>x<H><ext>` | ✅ PASS | TC-P-09 |
| F-13 | Extension matches source by default | ✅ PASS | TC-P-12 |
| F-14 | Inputs with the same name get separate output folders | ✅ PASS | TC-O-04, TC-O-05 |
| F-15 | `--sizes`: custom sizes with validation | ✅ PASS | TC-O-06, TC-O-07 |
| F-16 | `--format`: conversion to JPG, PNG, WebP | ✅ PASS | TC-O-08..11 |
| F-17 | `--output`: custom output folder | ✅ PASS | TC-O-05 |
| F-18 | `--file-size`: valid images just under, at and over the limit | ✅ PASS | TC-O-12..17, TC-O-19 |
| F-19 | `--accept`: set of files for an upload form with expected results in `index.csv` | ✅ PASS | TC-F-01..09 |
| F-20 | Works without a source image | ✅ PASS | TC-O-20, TC-F-01 |
| F-21 | Installs as the `image-resizer` command | ✅ PASS | CI step "Check the installed command" |
| F-22 | `--full`: less usual images and names | ✅ PASS | TC-X-01..05 |
| F-23 | AVIF, HEIC and SVG | ✅ PASS | TC-X-06, TC-X-07 |
| F-24 | `--save-profile`, `--profile`: the same set again | ✅ PASS | TC-X-08..10 |
| F-25 | `check`: uploads a set, compares the answers, writes reports | ✅ PASS | TC-C-01..13 |

### Image Processing Rules

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| P-01 | Aspect ratio preserved (cover-style) | ✅ PASS | `cover_crop()` in image_resizer/resizing.py; TC-P-03, TC-P-04 |
| P-02 | Image fills target canvas entirely | ✅ PASS | `scale = max(w_ratio, h_ratio)` logic |
| P-03 | Center crop when ratios differ | ✅ PASS | `left = (new_w - target_w) // 2` |
| P-04 | Exact pixel dimensions for all 4 outputs | ✅ PASS | TC-P-05..08, TC-B-01..03 |
| P-05 | ICC profile preserved | ✅ PASS | TC-P-23, TC-P-24, TC-O-09 |

### Verification & Logging

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| V-01 | Reopens saved file and reads actual dimensions | ✅ PASS | `Image.open(out_path)` after save |
| V-02 | Compares with target and prints verified dimensions per file | ✅ PASS | TC-P-13, TC-N-11 |
| V-03 | Prints source path and original dimensions | ✅ PASS | TC-P-14 |
| V-04 | Prints output folder path | ✅ PASS | TC-P-15 |
| V-05 | Compares the byte size of `--file-size` outputs with the target | ✅ PASS | TC-O-12 |

### Error Handling

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| E-01 | Non-zero exit code on invalid input (1: failed input, 2: wrong command line) | ✅ PASS | TC-N-01..08, TC-O-07, TC-O-11, TC-O-17 |
| E-02 | Non-zero exit code if output cannot be written | ✅ PASS | TC-N-09 |
| E-03 | Human-readable error for unsupported format | ✅ PASS | TC-N-03, TC-N-04, TC-N-05 |
| E-04 | Human-readable error for filesystem failure | ✅ PASS | TC-N-09 |
| E-05 | Error messages go to stderr | ✅ PASS | TC-N-10 |

### Non-Functional Requirements

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| NF-01 | Creating files needs no internet | ✅ PASS | Only `check` uses the network |
| NF-02 | Suitable for macOS and Linux | ✅ PASS | CI matrix: ubuntu-latest; local: macOS |
| NF-03 | Simple terminal run | ✅ PASS | `python resize.py <path>` |
| NF-04 | CI-friendly (exit codes, parseable stdout) | ✅ PASS | TC-I-01..03; GitHub Actions workflow |
| NF-05 | Expected runtime: seconds | ✅ PASS | Pillow resize of 4 outputs < 2s typical |

---

## Project Structure

```
image-resizer-for-upload-testing/
├── image_resizer/         # The package
│   ├── cli.py                 # Command line
│   ├── resizing.py            # Exact dimensions
│   ├── padding.py             # Exact file sizes
│   ├── form_set.py            # Set for an upload form
│   ├── form_profile.py        # Saved rules
│   ├── check.py               # Uploads to a form
│   └── report.py              # JUnit XML, HTML, Markdown
├── resize.py              # Runs the command from the source
├── pyproject.toml         # Installs the image-resizer command
├── requirements.txt       # Pillow>=13.0.0
├── requirements-dev.txt   # Runtime deps + pytest
├── README.md              # Usage documentation
├── CHANGELOG.md           # Versions
├── TEST_PLAN.md           # Test cases
├── ACCEPTANCE.md          # This document
├── .gitignore
├── .github/
│   └── workflows/
│       ├── ci.yml             # GitHub Actions: pytest on push/PR
│       └── publish.yml        # Publishing to PyPI, started by hand
└── tests/
    ├── conftest.py            # Shared fixtures
    ├── test_positive.py       # TC-P: 27 tests
    ├── test_negative.py       # TC-N: 11 tests
    ├── test_boundary.py       # TC-B: 7 tests
    ├── test_options.py        # TC-O: 68 tests
    ├── test_form.py           # TC-F: 21 tests
    ├── test_full.py           # TC-X: 27 tests
    ├── test_check.py          # TC-C: 42 tests
    └── test_integration.py    # TC-I: 3 tests
```

---

## CI Matrix

| Python | OS |
|--------|----|
| 3.11, 3.12, 3.13, 3.14 | ubuntu-latest |
| 3.14 | macos-latest |

Current status: [GitHub Actions](https://github.com/HenadziPaliukhovich/image-resizer-for-upload-testing/actions/workflows/ci.yml)

---

## Sign-off

| Role | Name | Status |
|------|------|--------|
| Developer / QA Lead | HenadziPaliukhovich | ✅ Ready for use |
