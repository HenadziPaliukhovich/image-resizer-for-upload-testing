# Image Resizer for Upload Testing

A local CLI tool that makes image files for testing upload forms:

- from the rules of a form, a full set of files it must accept and must reject, with the expected result for each
- from your images, copies in exact dimensions, formats and file sizes
- with your form's address, a check that uploads the set and reports every wrong decision

Creating files needs no internet access. Runs on macOS and Linux, needs Python 3.11 or newer.

## Install

With [pipx](https://pipx.pypa.io), as a command for the current user:

```bash
pipx install "image-resizer-for-upload-testing[heic] @ git+https://github.com/HenadziPaliukhovich/image-resizer-for-upload-testing.git"
image-resizer --version
```

`[heic]` adds HEIC, the photo format of iPhones; leave it out if you do not need it. AVIF works without it.

From a clone, in a virtual environment:

```bash
git clone https://github.com/HenadziPaliukhovich/image-resizer-for-upload-testing.git
cd image-resizer-for-upload-testing
python3 -m venv .venv
source .venv/bin/activate
pip install ".[heic]"
```

`python resize.py` is the same command run from the source; it only needs `pip install -r requirements.txt`. To upgrade, run the `pipx install` command again with `--force`.

## Test an upload form

The form says: JPG or PNG, up to 5 MB, from 300×300 to 4000×4000 px. No photo is needed:

```bash
image-resizer --accept jpg,png --min 300x300 --max 4000x4000 --file-size 5MB
```

This creates 40 files in `sample_form_test/`:

| Folder | Files |
|--------|-------|
| `accept/` | Smallest and largest dimensions, file sizes just under and exactly at the limit, `.JPG` and `.jpeg` extensions, a name with spaces and non-Latin letters |
| `reject/` | Dimensions 1 px outside the limits, a file 1 byte over the limit, empty and truncated files, a BMP and a text file renamed to `.jpg` / `.png`, an image renamed to `.txt`, other formats (WebP, GIF, BMP, TIFF, PDF, SVG, TXT) |
| `decide/` | A PNG renamed to `.jpg`: both formats are accepted, so agree with the team what is right |

Upload the files and compare the result with `index.csv`, which opens in any spreadsheet:

```
file,expected,reason,bytes
accept/300x300.jpg,accept,smallest allowed dimensions,25477
reject/299x300.jpg,reject,width 1 px below the minimum,25123
```

- Each file in `reject/` breaks only one rule, so if the form accepts it, the `reason` column names the missing check
- `--accept` takes `jpg`, `png`, `webp`, `gif`, `avif`, `heic` and `svg`; `--min`, `--max` and `--file-size` are optional, leave out what the form does not limit
- To use your own picture: `image-resizer photo.jpg --accept jpg,png ...`; the folder is then `photo_form_test/`
- If the limits do not fit a detailed picture into the file size, it is saved with less detail
- An existing set is never overwritten: remove the folder or choose another place with `--output`
- `--min` and `--max` are not tested with SVG, which has no size in pixels
- All files are harmless: a "script" name contains an ordinary image, and the script element in SVG is empty

### More files: `--full`

`--full` adds valid files that forms often handle wrongly:

| Files | What they test |
|-------|----------------|
| `cmyk.jpg`, `16bit.png`, `grayscale.jpg`, `palette.png`, `progressive.jpg`, `lossless.webp` | Reading less usual kinds of images |
| `transparent.png`, `transparent.webp` | What the published copy shows in transparent areas |
| `rotated.jpg` | Phone photo stored sideways with an EXIF orientation; must be shown upright |
| `gps.jpg`, `gps.heic`, ... | Metadata with a GPS location; the published copy should have none |
| `huge.png` | 10000×10000 px in a 12 KB file: the server should check dimensions before it opens the picture. Do not send it to a small shared server without warning its owner |
| `animated.gif`, `animated.webp`, `script.svg`, `photo.php.jpg`, `no_extension` | Cases to agree with the team, in `decide/` |
| 200 characters, several dots, `Bob's 100% & #1+2=3`, Arabic letters with an emoji, `photo.jpg.php` | File names |

### Save the rules: `--profile`

```bash
image-resizer --accept jpg,png --max 4000x4000 --file-size 5MB --full --save-profile avatar.toml
image-resizer --profile avatar.toml --output build
```

The second command creates the same files, byte for byte with the same Pillow version, in `build/avatar_form_test/`. Keep the profile in the repository of your project. It is a text file, and everything except `accept` is optional:

```toml
accept = ["jpg", "png"]
min = "300x300"
max = "4000x4000"
file-size = "5MB"
full = true
image = "photo.jpg"          # own picture, relative to this file

[expect]                     # decided by the team, by file name
"png_renamed.jpg" = "reject"

[upload]                     # for the check, see below
url = "https://staging.example.com/upload"
field = "avatar"

[upload.header]
Authorization = "Bearer ${UPLOAD_TOKEN}"
```

Options on the command line override the profile.

## Check the form automatically

> Use this only on systems that you own or are allowed to test. The accepted files stay on the server, and most of the others are invalid on purpose.

```bash
image-resizer check sample_form_test --url http://localhost:8000/upload --field file --report report.html
```

```
[OK] reject/empty.jpg — rejected (HTTP 422)
[FAIL] reject/bmp_renamed.jpg — accepted, must reject (HTTP 201): BMP image renamed to .jpg
[DECIDE] decide/png_renamed.jpg — accepted (HTTP 201): png image renamed to .jpg: ...

40 files: 2 wrong, 1 to agree on, 37 as expected
```

Files are sent one at a time, the way a browser sends a form, with a pause between them. With `--profile avatar.toml` instead of the folder, the set is created for this check and removed afterwards.

| Option | Description |
|--------|-------------|
| `--url URL` | Address the form sends the file to. There is no default |
| `--field NAME` | Name of the file field, `file` by default |
| `--form NAME=VALUE` | Another field of the form; can be repeated |
| `--header 'NAME: VALUE'` | Request header, e.g. for signing in; can be repeated. `${NAME}` in the value is taken from the environment |
| `--accepted-status`, `--rejected-status` | HTTP statuses of both decisions, `200-299` and `400,413,415,422` by default. For a form that redirects after success: `--accepted-status 302` |
| `--rejected-text TEXT` | Text in the answer that means "rejected", for forms that always answer with 200 |
| `--delay SECONDS` | Pause between uploads, 0.5 by default. At least 0.1, except for a form on the same computer |
| `--timeout SECONDS` | How long to wait for the server, 60 by default |
| `--report FILE` | `.xml` (JUnit), `.html` or `.md`; can be repeated |

- Any other answer, such as 401, 404 or 500, is an error and never counts as "rejected". If the very first file gets one, or five files in a row, the check stops
- Edit the `expected` column of `index.csv` to record a decision; the check uses it. A file saved from Excel with semicolons works too
- Reports have the address without its query, no headers, and up to 200 characters of unexpected answers; header, `--form` and query values of 8 characters or more are replaced with `***` there
- `HTTPS_PROXY`, `NO_PROXY` and `SSL_CERT_FILE` (own certificate authority) are respected
- Exit code 0: every file got the expected answer; 1: a wrong decision, an error or an interrupted check; 2: wrong command line, profile or folder

In GitHub Actions, after the step that starts your application:

```yaml
- run: pipx install git+https://github.com/HenadziPaliukhovich/image-resizer-for-upload-testing.git
- run: image-resizer check --profile avatar.toml --url http://localhost:8000/upload --report upload.xml --report upload.md
- run: cat upload.md >> "$GITHUB_STEP_SUMMARY"
  if: always()
```

GitLab and Jenkins read `upload.xml` as a JUnit report.

## Resize images

```bash
python resize.py path/to/image.jpg
```

Output subfolder `<name>_resized/` is created next to the source file, containing:

| File | Dimensions |
|------|------------|
| `1920x1080.jpg` | 1920 × 1080 px |
| `1280x720.jpg` | 1280 × 720 px |
| `800x600.jpg` | 800 × 600 px |
| `400x300.jpg` | 400 × 300 px |

Several files and folders can be given in one run:

```bash
python resize.py photo.jpg logo.png path/to/folder
```

- From a folder, only images directly inside it are taken; subfolders and hidden files are skipped
- A failed file does not stop the others; failed inputs are listed at the end
- If two inputs would share an output folder (`photo.jpg` and `photo.png`), the second one gets `photo_2_resized/`

### Options

| Option | Description |
|--------|-------------|
| `--sizes 1920x1080,500x500` | Custom sizes instead of the default four; each side from 1 to 8000 px |
| `--format jpg\|png\|webp\|avif` | Convert outputs to this format; by default the source extension is kept |
| `--file-size 5MB` | Also create files just under, exactly at and just over this size (see below) |
| `--output DIR` | Create the output folders in `DIR` instead of next to the source |
| `--accept`, `--min`, `--max`, `--full`, `--profile`, `--save-profile` | Create a set for testing a form instead of resizing (see above) |

Without an image, but with `--sizes`, `--format` or `--file-size`, a generated picture is used and the files go to `sample_resized/` in the current folder.

### Upload limit testing

```bash
python resize.py photo.jpg --file-size 5MB
```

In addition to the resized images, this creates three valid images for checking a file size limit:

| File | Size |
|------|------|
| `5MB_under.jpg` | 5,242,879 bytes (limit − 1) |
| `5MB_exact.jpg` | 5,242,880 bytes |
| `5MB_over.jpg` | 5,242,881 bytes (limit + 1) |

- Units are binary: 1KB = 1024 bytes, 1MB = 1024 × 1024 bytes. For a decimal limit give plain bytes: `--file-size 5000000`. Whole numbers only, up to 500MB
- The smallest of the requested sizes (400×300 by default) is padded with data that viewers ignore: JPEG comments, a PNG private chunk, a GIF application extension, an unknown WebP chunk, or a free space box in AVIF and HEIC. Pixels are not changed. A server that re-encodes or strips metadata will make the file small again
- WebP files always have an even size, so for WebP the difference is 2 bytes and an odd limit is an error
- Only JPG, PNG, GIF, WebP, AVIF and HEIC outputs are supported; for other sources add `--format`
- If the image itself is larger than the requested size, the file is reported as failed

## Processing Rules

- Aspect ratio is preserved via **cover-style resize**
- Image is cropped from the **center** to exact target dimensions
- EXIF orientation is applied first, so rotated phone photos come out upright (the printed source size is the upright size)
- Output extension matches the input file extension unless `--format` is given
- JPEG output is saved at quality 95; transparent areas are flattened on white
- PNG and WebP transparency is preserved
- The ICC colour profile is preserved in JPG, PNG and WebP output; it is dropped if the image is converted to another colour space
- Actual saved dimensions are compared with the target and printed after each file

## Supported Formats

JPG and PNG are the supported formats. Other formats that Pillow can both read and write (GIF, WebP, AVIF, BMP, TIFF, and HEIC with the extra) are accepted too, but only the **first frame** of an animated or multi-page file is kept.

## Example Output

```
Source: /home/user/test/photo.jpg (3840x2160)
Output folder: /home/user/test/photo_resized

[OK] 1920x1080.jpg — verified 1920x1080
[OK] 1280x720.jpg — verified 1280x720
[OK] 800x600.jpg — verified 800x600
[OK] 400x300.jpg — verified 400x300
```

## Limits

- Each side in `--sizes`, `--min` and `--max` is up to 8000 px, a file size up to 500MB
- A set for JPG and PNG up to 4000×4000 px and 5MB takes about 10 seconds, 40 MB on disk and 350 MB of memory. With 8000×8000 px, 500MB and `--full`: about 40 seconds, 3 GB on disk and 1.1 GB of memory

## Error Handling

These are the codes for creating files; for `check` see above.

Exit code 1 — at least one input failed:

- path does not exist
- folder has no images or cannot be read
- format is unsupported
- output cannot be written
- a saved file does not have the target dimensions or file size
- a form set cannot be created completely, e.g. the file size limit is too small, or its folder already has files

Exit code 2 — wrong command line (no input and no options, unknown option, invalid value); nothing is created.

## Tests

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

Tests for HEIC are skipped unless `pillow-heif` is installed.

## Release

1. Change the version in `image_resizer/__init__.py` and describe it in [CHANGELOG.md](CHANGELOG.md)
2. Once, on PyPI and on TestPyPI: add a [trusted publisher](https://docs.pypi.org/trusted-publishers/) for this repository, workflow `publish.yml`, environment `pypi` or `testpypi`
3. Run the workflow **Publish to PyPI** in GitHub Actions on `main`, first for `testpypi`, then for `pypi`
