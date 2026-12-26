"""Growing an encoded image to an exact file size without touching its pixels."""

import functools
import zlib

MIN_PADDING = 12  # empty PNG chunk; other formats except GIF need less
MIN_GIF_PADDING = 17  # application extension with one byte of data


# Cached, so that a large file is built from one block and not from thousands
@functools.lru_cache(maxsize=2)
def jpeg_segment(size: int) -> bytes:
    return b"\xff\xfe" + (size - 2).to_bytes(2, "big") + bytes(size - 4)


@functools.lru_cache(maxsize=2)
def png_chunk(size: int) -> bytes:
    body = b"paDd" + bytes(size - 12)
    return (size - 12).to_bytes(4, "big") + body + zlib.crc32(body).to_bytes(4, "big")


@functools.lru_cache(maxsize=2)
def gif_block(size: int) -> bytes:
    return bytes([size - 1]) + bytes(size - 1)


def pad_jpeg(data: bytes, padding: int) -> bytes:
    """Add comment (COM) segments after the leading APPn segments."""
    pos = 2
    while data[pos] == 0xFF and 0xE0 <= data[pos + 1] <= 0xEF:
        pos += 2 + int.from_bytes(data[pos + 2:pos + 4], "big")
    segments = []
    while padding:
        size = min(padding, 65537)  # 2-byte marker + up to 65535 bytes
        if 0 < padding - size < 4:
            size -= 4  # leave room for one more complete segment
        segments.append(jpeg_segment(size))
        padding -= size
    return b"".join((data[:pos], *segments, data[pos:]))


def pad_png(data: bytes, padding: int) -> bytes:
    """Add private ancillary chunks before the final IEND chunk."""
    chunks = []
    while padding:
        size = min(padding, 1024 * 1024)  # libpng may reject chunks over 8 MB
        if 0 < padding - size < 12:
            size -= 12  # leave room for one more complete chunk
        chunks.append(png_chunk(size))
        padding -= size
    return b"".join((data[:-12], *chunks, data[-12:]))


def pad_webp(data: bytes, padding: int) -> bytes:
    """Add an unknown chunk at the end, which readers must ignore."""
    riff_size = (len(data) + padding - 8).to_bytes(4, "little")
    chunk_size = (padding - 8).to_bytes(4, "little")
    return b"".join(
        (data[:4], riff_size, data[8:], b"paDd", chunk_size, bytes(padding - 8))
    )


def pad_gif(data: bytes, padding: int) -> bytes:
    """Add an application extension before the trailer byte."""
    blocks = []
    padding -= 15  # 14-byte extension header and the closing zero
    while padding:
        size = min(padding, 256)  # length byte + up to 255 bytes
        if padding - size == 1:
            size -= 1  # leave room for one more complete block
        blocks.append(gif_block(size))
        padding -= size
    return b"".join(
        (data[:-1], b"\x21\xff\x0bPADDING_1.0", *blocks, b"\x00", data[-1:])
    )


def pad_heif(data: bytes, padding: int) -> bytes:
    """Add a free space box at the end, for AVIF and HEIC."""
    return b"".join((data, padding.to_bytes(4, "big"), b"free", bytes(padding - 8)))


PADDERS = {
    "JPEG": pad_jpeg,
    "PNG": pad_png,
    "WEBP": pad_webp,
    "GIF": pad_gif,
    "AVIF": pad_heif,
    "HEIF": pad_heif,
}


def pad_image(data: bytes, output_format: str, file_size: int) -> bytes:
    """Grow an encoded image to exactly file_size bytes without touching its pixels."""
    padding = file_size - len(data)
    if padding == 0:
        return data
    if padding < (MIN_GIF_PADDING if output_format == "GIF" else MIN_PADDING):
        raise ValueError(f"image takes {len(data)} bytes, cannot make it {file_size}")
    if output_format == "WEBP" and padding % 2:
        raise ValueError(f"WebP files have an even size, cannot make it {file_size}")
    return PADDERS[output_format](data, padding)
