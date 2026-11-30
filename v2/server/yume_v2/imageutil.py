"""Small PNG helpers used by the mock engine and the smoke checks."""

from __future__ import annotations

import io
import struct
import zlib
from typing import Any

from yume_v2.config import MEAN_MAX, MEAN_MIN, PHASH_MAX, STD_MIN


def solid_png(width: int, height: int, seed: int) -> bytes:
    """Deterministic, non-blank RGB PNG. Same seed and size always match."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            value = (seed * 17 + x * 13 + y * 29) & 255
            raw.extend((30 + (value % 180), 40 + ((value * 3) % 160), 25 + ((value * 5) % 170)))
    compressed = zlib.compress(bytes(raw), 1)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")


def pixels(png: bytes) -> list[int]:
    from PIL import Image

    image = Image.open(io.BytesIO(png)).convert("RGB")
    return [channel for pixel in image.getdata() for channel in pixel]


def mean_std(png: bytes) -> tuple[float, float]:
    values = pixels(png)
    count = len(values) or 1
    mean = sum(values) / count
    var = sum((value - mean) ** 2 for value in values) / count
    return mean, var ** 0.5


def not_blank(png: bytes, mean_min: float = MEAN_MIN, mean_max: float = MEAN_MAX, std_min: float = STD_MIN) -> tuple[bool, float, float]:
    mean, std = mean_std(png)
    return mean_min <= mean <= mean_max and std > std_min, mean, std


def average_hash(png: bytes, size: int = 8) -> int:
    from PIL import Image

    image = Image.open(io.BytesIO(png)).convert("L").resize((size, size))
    values = list(image.getdata())
    avg = sum(values) / len(values)
    bits = 0
    for value in values:
        bits = (bits << 1) | (1 if value >= avg else 0)
    return bits


def hash_distance(left: bytes, right: bytes) -> int:
    value = average_hash(left) ^ average_hash(right)
    return value.bit_count()


def close_enough(left: bytes, right: bytes, limit: int = PHASH_MAX) -> bool:
    return hash_distance(left, right) <= limit
