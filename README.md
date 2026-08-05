# Image Resizer for Upload Testing

A local CLI tool that resizes one source image into multiple exact-dimension copies for QA upload testing workflows.

No internet access required. Runs on macOS and Linux.

## Requirements

```bash
pip install Pillow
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

## Processing Rules

- Aspect ratio is preserved via **cover-style resize**
- Image is cropped from the **center** to exact target dimensions
- Output extension matches the input file extension
- Actual saved dimensions are verified and printed after each file

## Example Output

```
Source: /home/user/test/photo.jpg (3840x2160)
Output folder: /home/user/test/photo_resized/

[OK] 1920x1080.jpg — verified 1920x1080
[OK] 1280x720.jpg  — verified 1280x720
[OK] 800x600.jpg   — verified 800x600
[OK] 400x300.jpg   — verified 400x300
```

## Error Handling

- Exits with code 1 if path does not exist
- Exits with code 1 if path is a directory
- Exits with code 1 if format is unsupported
- Exits with code 1 if output cannot be written
