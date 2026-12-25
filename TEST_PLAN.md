# Test Plan — Image Resizer for Upload Testing

## Scope

CLI utility `resize.py` that takes one input image and produces four resized output files.

---

## Test Environment

- OS: macOS / Ubuntu Linux
- Python: 3.10+
- Dependencies: Pillow >= 10.0.0, pytest (`requirements-dev.txt`)
- Run: `python resize.py <path>`

---

## TC-P: Positive Test Cases

| ID | Title | Input | Expected Result |
|----|-------|-------|-----------------|
| TC-P-01 | Resize valid JPG (landscape) | `photo.jpg` (3840x2160) | Output folder `photo_resized/` created; 4 files with exact dimensions; exit code 0 |
| TC-P-02 | Resize valid PNG (landscape) | `image.png` (1920x1200) | Same as above; output extension `.png` |
| TC-P-03 | Resize valid JPG (portrait) | `portrait.jpg` (1080x1920) | 4 files created with exact target dimensions; cover-crop from center |
| TC-P-04 | Resize valid JPG (square) | `square.jpg` (2000x2000) | 4 files with correct dimensions; no distortion |
| TC-P-05 | Output dimensions 1920x1080 | Any valid source | Saved file verified as exactly 1920x1080 px |
| TC-P-06 | Output dimensions 1280x720 | Any valid source | Saved file verified as exactly 1280x720 px |
| TC-P-07 | Output dimensions 800x600 | Any valid source | Saved file verified as exactly 800x600 px |
| TC-P-08 | Output dimensions 400x300 | Any valid source | Saved file verified as exactly 400x300 px |
| TC-P-09 | Output file naming | `my_photo.jpg` | Files named `1920x1080.jpg`, `1280x720.jpg`, `800x600.jpg`, `400x300.jpg` |
| TC-P-10 | Output subfolder naming | `my_photo.jpg` | Subfolder named `my_photo_resized/` |
| TC-P-11 | Output folder created next to source | Source in `~/Downloads/test.jpg` | `~/Downloads/test_resized/` created |
| TC-P-12 | Extension preserved for PNG | `banner.png` | All 4 outputs have `.png` extension |
| TC-P-13 | Verified dimensions printed to stdout | Any valid source | Each line contains `[OK] <file> — verified <WxH>` |
| TC-P-14 | Source path and dimensions printed | Any valid source | First output line: `Source: <path> (<W>x<H>)` |
| TC-P-15 | Output folder path printed | Any valid source | Second output line: `Output folder: <path>` |
| TC-P-16 | Source smaller than target | `tiny.jpg` (320x240) | Image upscaled; 4 files created with correct dimensions |
| TC-P-17 | Re-run overwrites existing output | Run twice on same image | Second run completes successfully; output files replaced |
| TC-P-18 | Absolute path argument | `/Users/qa/images/test.jpg` | Tool resolves absolute path correctly; exit code 0 |
| TC-P-19 | Relative path argument | `./images/test.jpg` | Tool resolves relative path correctly; exit code 0 |
| TC-P-20 | EXIF orientation applied | `phone.jpg` with orientation 6 | Outputs are upright; no leftover orientation tag |
| TC-P-21 | Transparent image data with `.jpg` extension | RGBA / LA / palette PNG named `.jpg` | Valid JPEG outputs; transparent areas flattened on white |
| TC-P-22 | Palette PNG | `palette.png` with transparency | Smooth resize; transparency preserved |

---

## TC-N: Negative Test Cases

| ID | Title | Input | Expected Result |
|----|-------|-------|-----------------|
| TC-N-01 | Non-existent file path | `python resize.py /no/such/file.jpg` | Prints `ERROR: Path does not exist`; exit code 1 |
| TC-N-02 | Directory passed as argument | `python resize.py ~/Downloads/` | Prints `ERROR: Path is a directory`; exit code 1 |
| TC-N-03 | Unsupported file format — TXT | `python resize.py notes.txt` | Prints `ERROR: Unsupported or invalid image format`; exit code 1 |
| TC-N-04 | Unsupported file format — PDF | `python resize.py doc.pdf` | Prints `ERROR: Unsupported or invalid image format`; exit code 1 |
| TC-N-05 | Corrupted image file | `python resize.py broken.jpg` (invalid bytes) | Prints `ERROR: Unsupported or invalid image format`; exit code 1 |
| TC-N-06 | Zero-byte file | `python resize.py empty.jpg` | Prints `ERROR: Unsupported or invalid image format`; exit code 1 |
| TC-N-07 | No arguments provided | `python resize.py` | Prints `Usage: python resize.py <image_path>`; exit code 1 |
| TC-N-08 | Too many arguments | `python resize.py a.jpg b.jpg` | Prints `Usage: python resize.py <image_path>`; exit code 1 |
| TC-N-09 | Output folder not writable | A file occupies the `<name>_resized` path | Prints `ERROR: Cannot create output folder`; exit code 1 |
| TC-N-10 | Error messages go to stderr | Any error case | Error text appears on stderr, not stdout |
| TC-N-11 | Saved size differs from target | Simulated wrong output size | Prints `[FAIL]` with expected and actual size; exit code 1 |

---

## TC-B: Boundary / Edge Cases

| ID | Title | Input | Expected Result |
|----|-------|-------|-----------------|
| TC-B-01 | Source exactly matches target size | `1920x1080.jpg` | Output is pixel-identical copy; no distortion |
| TC-B-02 | Very wide panoramic source | `panorama.jpg` (8000x1000) | Cover-crop applied; all 4 outputs at exact dimensions |
| TC-B-03 | Very tall source | `tall.jpg` (600x8000) | Cover-crop applied; all 4 outputs at exact dimensions |
| TC-B-04 | Filename with spaces | `my photo.jpg` | Tool handles spaces in path; outputs created correctly |
| TC-B-05 | Filename with special characters | `test-image_v2.jpg` | Tool handles special chars; exit code 0 |
| TC-B-06 | Source in deeply nested path | `/a/b/c/d/e/img.jpg` | Output folder created at correct location |
| TC-B-07 | Animated GIF | `anim.gif` (2 frames) | Only the first frame is resized; exit code 0 |

---

## TC-I: Integration / Scripting

| ID | Title | Steps | Expected Result |
|----|-------|-------|-----------------|
| TC-I-01 | Run as part of a shell script | `#!/bin/bash\npython resize.py test.jpg` | Script exits 0; outputs created |
| TC-I-02 | Exit code propagates in CI | `python resize.py bad.jpg; echo $?` | Echoes `1` on failure |
| TC-I-03 | Stdout parseable for automation | Capture stdout | Each OK line follows `[OK] <file> — verified <W>x<H>` format |

---

## Acceptance Criteria Mapping

| Acceptance Criterion | Covered By |
|----------------------|------------|
| Creates output subfolder next to source | TC-P-10, TC-P-11 |
| Four files named by required size | TC-P-09 |
| Each file has exact pixel dimensions | TC-P-05..08 |
| Prints actual verified dimensions | TC-P-13, TC-N-11 |
| No internet access required | Non-functional (verify offline) |
| Error + exit code 1 for invalid input | TC-N-01..11 |
