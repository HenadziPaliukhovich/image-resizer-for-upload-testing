# Test Plan — Image Resizer for Upload Testing

## Scope

CLI utility `image-resizer` (`resize.py` in the source) that takes one or more images or folders and produces resized output files (four per image by default), or creates a set of files for testing an upload form, or uploads such a set and checks the answers.

---

## Test Environment

- OS: macOS / Ubuntu Linux
- Python: 3.11+
- Dependencies: Pillow >= 13.0.0, pytest (`requirements-dev.txt`), optionally pillow-heif
- Run: `python resize.py <path> [...] [options]`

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
| TC-P-23 | ICC profile in JPEG | `profile.jpg` with an sRGB profile | Outputs contain the same profile |
| TC-P-24 | ICC profile of another colour space | Grey + alpha PNG named `.jpg` with a grey profile | Flattened to RGB; the grey profile is dropped |

---

## TC-N: Negative Test Cases

| ID | Title | Input | Expected Result |
|----|-------|-------|-----------------|
| TC-N-01 | Non-existent file path | `python resize.py /no/such/file.jpg` | Prints `ERROR: Path does not exist`; exit code 1 |
| TC-N-02 | Folder without images | `python resize.py folder/` | Prints `ERROR: No images found in folder`; exit code 1 |
| TC-N-03 | Unsupported file format — TXT | `python resize.py notes.txt` | Prints `ERROR: Unsupported or invalid image format`; exit code 1 |
| TC-N-04 | Unsupported file format — PDF | `python resize.py doc.pdf` | Prints `ERROR: Unsupported or invalid image format`; exit code 1 |
| TC-N-05 | Corrupted image file | `python resize.py broken.jpg` (invalid bytes) | Prints `ERROR: Unsupported or invalid image format`; exit code 1 |
| TC-N-06 | Zero-byte file | `python resize.py empty.jpg` | Prints `ERROR: Unsupported or invalid image format`; exit code 1 |
| TC-N-07 | No arguments provided | `python resize.py` | Prints usage; exit code 2 |
| TC-N-08 | Broken and missing files among valid ones | `python resize.py a.jpg b.jpg missing.jpg c.jpg` | Valid files are processed; failed inputs are listed; exit code 1 |
| TC-N-09 | Output folder not writable | A file occupies the `<name>_resized` path | Prints `ERROR: Cannot create output folder`; exit code 1 |
| TC-N-10 | Error messages go to stderr | Any error case | Error text appears on stderr, not stdout |
| TC-N-11 | Saved size differs from target | Simulated wrong output size | Prints `[FAIL]` with expected and actual size; exit code 1 |

Changed when several inputs were introduced (all three used to be errors with exit code 1):

- TC-N-02: a folder is now a valid input, only a folder without images is an error
- TC-N-07: usage errors are now reported by `argparse`, so the exit code is 2 instead of 1
- TC-N-08: "too many arguments" no longer exists; the case now covers a partly failed run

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
| TC-B-08 | Extremely long source | 2x6000, 6000x2 | Only the visible part is resized, so memory use does not depend on the shape; the crop is centred |

---

## TC-O: Several Inputs and Options

| ID | Title | Input | Expected Result |
|----|-------|-------|-----------------|
| TC-O-01 | Several files | `a.jpg b.png` | Each file gets its own output folder; exit code 0 |
| TC-O-02 | Folder | Folder with images, a text file, a hidden file and a subfolder | Only images directly in the folder are processed |
| TC-O-03 | Same file given twice | `a.jpg` and its folder | Processed once |
| TC-O-04 | Same stem | `photo.jpg Photo.png` | Folders `photo_resized/` and `Photo_2_resized/` |
| TC-O-05 | Output folder | `a/photo.jpg b/photo.jpg --output new/out` | Folder created; `photo_resized/` and `photo_2_resized/` inside; nothing next to the sources |
| TC-O-06 | Custom sizes | `--sizes "500x500, 1X8000,500x500"` | Only `500x500` and `1x8000` created |
| TC-O-07 | Invalid sizes | Empty, `500`, `0x100`, `100x8001`, `-5x5`, ... | Prints `invalid size`; nothing created; exit code 2 |
| TC-O-08 | Format conversion | RGB, CMYK, grey, palette and transparent sources to `jpg`, `png`, `webp` | Extension and real format match `--format`; exact dimensions |
| TC-O-09 | Transparency and ICC profile on conversion | Transparent PNG with a profile, `--format webp` | Both are kept |
| TC-O-10 | 16-bit greyscale on conversion | 16-bit PNG, `--format jpg` / `webp`; big-endian TIFF | Brightness is kept |
| TC-O-11 | Unknown format | `--format heic` | Prints `invalid choice`; exit code 2 |
| TC-O-12 | Files around the size limit | `--file-size` `5mb`, `500KB`, `5000000` for JPG, PNG, WebP | `_under`, `_exact`, `_over` files with exact byte sizes; open in Pillow; pixels unchanged |
| TC-O-13 | Padding boundaries | Padding around the JPEG segment and PNG chunk limits | Exact size; pixels unchanged |
| TC-O-14 | File size too small | `--file-size 100B` | Resized images created; `[FAIL]` for the limit files; exit code 1 |
| TC-O-15 | Odd limit for WebP | `--format webp --file-size 500001` | Prints that WebP files have an even size; exit code 1 |
| TC-O-16 | File size for another format | `photo.bmp --file-size 5MB` | Prints supported formats; exit code 1 |
| TC-O-17 | Invalid file size | Empty, `0`, `-5MB`, `1.5MB`, `501MB`, ... | Prints `invalid file size`; nothing created; exit code 2 |
| TC-O-18 | All options together | Folder with `--sizes`, `--format`, `--file-size`, `--output` | Exactly the expected files for each image |
| TC-O-19 | File size for GIF | `photo.gif --file-size 300KB`; padding around the sub-block limit | Exact size; pixels unchanged; still one frame |
| TC-O-20 | No image, but an option | `--sizes 500x500 --format png` | `sample_resized/` created from a generated picture |

TC-O-16 used a GIF before GIF padding was added.

---

## TC-F: Upload Form Set

TC-F-01..03 upload every file to a local HTTP server that enforces the rules, and compare its answers with `index.csv`.

| ID | Title | Input | Expected Result |
|----|-------|-------|-----------------|
| TC-F-01 | Form that follows its rules | `--accept jpg,png --min 300x300 --max 4000x4000 --file-size 5MB` | 40 files, all listed in the index; every answer is the expected one |
| TC-F-02 | Form that forgets one rule | Same set; the server skips the extension, size, damage, content, minimum or maximum check | Only the files for that rule get an unexpected answer |
| TC-F-03 | Four formats, own photo, low odd limit | `photo.png --accept webp,gif,png,JPEG --min 1x500 --max 1500x900 --file-size 100001` | Every answer is the expected one; no exact file for WebP |
| TC-F-04 | Only formats known | `--accept png` | No files for the missing limits |
| TC-F-05 | Set already exists | Run twice | Second run fails with exit code 1; the index is kept |
| TC-F-06 | Limit too small | `--accept jpg --file-size 100B` | `[FAIL]` for images; exit code 1; the index lists created files only |
| TC-F-07 | Wrong options | Unknown format, `--min` alone, `--min` over `--max`, `--accept` with `--sizes` or a folder | Exit code 2; nothing created |
| TC-F-08 | Broken source | `broken.jpg --accept jpg` | Prints `Cannot read image`; exit code 1; nothing created |
| TC-F-09 | Tiny source, one allowed size | 1x1 source, `--min 500x500 --max 500x500` | Set created |

---

## TC-X: Full Set, New Formats, Profiles

| ID | Title | Input | Expected Result |
|----|-------|-------|-----------------|
| TC-X-01 | Full set against a form that follows its rules | `--accept jpg,png,webp,gif --min 300x200 --max 4000x3000 --file-size 2MB --full` | Every answer is the expected one |
| TC-X-02 | Unusual images and names | Same set | Colour mode, bit depth, frames, EXIF orientation, GPS and names are as the reason says; `huge.png` is under 20 KB |
| TC-X-03 | Without `--full` | `--accept png` | No unusual files |
| TC-X-04 | Detailed photo, low limit | Noise picture, `--file-size 60KB --full` | Every answer is the expected one; a 16-bit image that cannot fit is an error |
| TC-X-05 | Only landscape sizes allowed | `--min 600x100 --max 900x200 --full` | No `rotated.jpg` |
| TC-X-06 | AVIF and HEIC | `--accept avif` / `heic`; HEIC source; CMYK to AVIF | Exact file sizes and dimensions; without `pillow-heif` a hint how to install it |
| TC-X-07 | SVG | `--accept svg --file-size 50KB --full` | Valid XML, exact file size, `truncated.svg` is not valid; the script element is empty |
| TC-X-08 | Saved profile | `--save-profile`, then `--profile` | The same files, byte for byte |
| TC-X-09 | Decisions, own picture, override | `[expect]`, `image`, `--min` on the command line | The file is in the agreed folder; the command line wins |
| TC-X-10 | Mistakes in the profile | Unknown key or file, broken TOML, wrong values, existing file for `--save-profile` | Clear message; nothing created |
| TC-X-11 | Console without Unicode | `PYTHONIOENCODING=cp1252` | Set created |

---

## TC-C: Check of a Form

The form is a local HTTP server that enforces the rules or gives a fixed answer.

| ID | Title | Input | Expected Result |
|----|-------|-------|-----------------|
| TC-C-01 | Form that follows its rules | `check --accept ... --url` | 40 uploads; exit code 0; JUnit report without failures |
| TC-C-02 | Form without one check | Same; the server skips the content check | Only the two files for that rule fail; exit code 1; the query of the address is not in the reports |
| TC-C-03 | Markup and control characters in the answer | `<script>`, `]]>`, `\0` | Valid XML, escaped HTML and Markdown; repeated request headers are hidden |
| TC-C-04 | Request | `--field`, `--form`, `--header` with `${NAME}` | Sent as a browser does; the token is not printed; a variable that is not set is an error |
| TC-C-05 | Other kinds of answers | Always 200 with an error text, also in windows-1251; redirect | Understood with `--rejected-text`, `--accepted-status`; the redirect is not followed |
| TC-C-06 | No decision | 302, 401, 404, 500, no server, timeout, not HTTP, all files rejected | Error or warning; exit code 1; stops after the first file |
| TC-C-07 | Early answer 413 | Server answers and closes while a 30 MB file is being sent, or answers and stops reading | Rejected |
| TC-C-08 | 429 with Retry-After | Third request | Waits, then sends the file again |
| TC-C-09 | Edited or wrong index | Semicolons, changed `expected`; path outside the folder, missing file or column | The new expectation is used; a wrong index is an error and nothing is sent |
| TC-C-10 | Wrong options | No address, wrong address, header, status, report | Exit code 2; nothing sent; the text of a wrong header or address is not printed |
| TC-C-11 | Profile with `[upload]` | `check --profile avatar.toml` | Set created, checked and removed |
| TC-C-12 | Ctrl+C | After the first file | Report written, the rest is "not sent"; exit code 1 |
| TC-C-13 | Proxy | `http_proxy` | Requests go through it; at least 0.1 s between uploads |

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
| Four files named by required size by default | TC-P-09 |
| Each file has exact pixel dimensions | TC-P-05..08 |
| Prints actual verified dimensions | TC-P-13, TC-N-11 |
| Creating files needs no internet access | Non-functional (verify offline) |
| Error + exit code 1 for invalid input | TC-N-01..06, TC-N-08..11 |
| Error + exit code 2 for wrong command line | TC-N-07, TC-O-07, TC-O-11, TC-O-17 |
| Several files and folders in one run | TC-O-01..04, TC-N-08 |
| Custom sizes, format and output folder | TC-O-05..11, TC-O-18 |
| Files around the upload size limit | TC-O-12..19 |
| Full set for testing a form, with expected results | TC-F-01..09 |
| Works without a source image | TC-O-20, TC-F-01 |
| Less usual images and names, AVIF, HEIC, SVG | TC-X-01..07 |
| Repeatable set from a saved profile | TC-X-08..11 |
| Automatic check of a form with reports | TC-C-01..13 |
