# Image Resizer for Upload Testing

A local CLI tool that resizes source images into multiple exact-dimension copies for QA upload testing workflows.

No internet access required. Runs on macOS and Linux.

## Requirements

```bash
pip install -r requirements.txt
```

## Usage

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
| `--format jpg\|png\|webp` | Convert outputs to this format; by default the source extension is kept |
| `--file-size 5MB` | Also create files just under, exactly at and just over this size (see below) |
| `--output DIR` | Create the `<name>_resized/` folders in `DIR` instead of next to the source |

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
- The smallest of the requested sizes (400×300 by default) is padded with data that viewers ignore: JPEG comments, a PNG private chunk or an unknown WebP chunk. Pixels are not changed. A server that re-encodes or strips metadata will make the file small again
- WebP files always have an even size, so for WebP the difference is 2 bytes and an odd limit is an error
- Only JPG, PNG and WebP outputs are supported; for other sources add `--format`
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

JPG and PNG are the supported formats. Other formats that Pillow can both read and write (GIF, WebP, BMP, TIFF) are accepted too, but only the **first frame** of an animated or multi-page file is kept.

## Example Output

```
Source: /home/user/test/photo.jpg (3840x2160)
Output folder: /home/user/test/photo_resized

[OK] 1920x1080.jpg — verified 1920x1080
[OK] 1280x720.jpg — verified 1280x720
[OK] 800x600.jpg — verified 800x600
[OK] 400x300.jpg — verified 400x300
```

## Error Handling

Exit code 1 — at least one input failed:

- path does not exist
- folder has no images or cannot be read
- format is unsupported
- output cannot be written
- a saved file does not have the target dimensions or file size

Exit code 2 — wrong command line (no input, unknown option, invalid value); nothing is created.

## Tests

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```
