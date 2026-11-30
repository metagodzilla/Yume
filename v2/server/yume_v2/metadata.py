"""A1111 parameters text and the PNG tEXt chunk Civitai reads."""

from __future__ import annotations

import json
import re
import struct
import zlib
from typing import Any

from yume_v2.config import CLIP_SKIP, SAMPLER_LABEL, WAI_NAME, WAI_VERSION_ID


def model_hash10(sha256: str) -> str:
    return (sha256 or "").strip().lower()[:10]


def lora_hash12(sha256: str) -> str:
    return (sha256 or "").strip().lower()[:12]


def resources(checkpoint_id: int, loras: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [{"type": "checkpoint", "modelVersionId": int(checkpoint_id or WAI_VERSION_ID), "modelName": WAI_NAME}]
    for lora in loras:
        if not lora.get("versionId"):
            continue
        rows.append({"type": "lora", "modelVersionId": int(lora["versionId"]), "modelName": lora.get("name") or "", "weight": float(lora.get("weight") or 0.8)})
    return rows


def parameters_text(
    *,
    positive: str,
    negative: str,
    steps: int,
    cfg: float,
    seed: int,
    width: int,
    height: int,
    model_sha256: str,
    model_name: str = WAI_NAME,
    loras: list[dict[str, Any]] | None = None,
    checkpoint_id: int = WAI_VERSION_ID,
    clip_skip: int = CLIP_SKIP,
) -> str:
    stack = list(loras or [])
    parts = [
        f"Steps: {int(steps)}",
        f"Sampler: {SAMPLER_LABEL}",
        "Schedule type: Automatic",
        f"CFG scale: {cfg}",
        f"Seed: {int(seed)}",
        f"Size: {int(width)}x{int(height)}",
        f"Model hash: {model_hash10(model_sha256)}",
        f"Model: {model_name}",
        f"Clip skip: {int(clip_skip)}",
    ]
    if stack:
        rendered = ", ".join(f"{item.get('name') or item.get('filename')}: {lora_hash12(str(item.get('sha256') or ''))}" for item in stack)
        parts.append(f'Lora hashes: "{rendered}"')
    parts.append("Version: yume-v2")
    parts.append("Civitai resources: " + json.dumps(resources(checkpoint_id, stack), separators=(",", ":")))
    return f"{positive}\nNegative prompt: {negative}\n{', '.join(parts)}"


def parse_parameters(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    negative = ""
    settings = lines[-1] if lines else ""
    positive_lines: list[str] = []
    for line in lines:
        if line.startswith("Negative prompt:"):
            negative = line.split(":", 1)[1].strip()
        elif line.startswith("Steps:"):
            settings = line
        else:
            positive_lines.append(line)
    found: dict[str, Any] = {"positive": "\n".join(positive_lines).strip(), "negative": negative}

    def grab(label: str) -> str:
        match = re.search(rf"{re.escape(label)}: ([^,]+)", settings)
        return match.group(1).strip().strip('"') if match else ""

    found["steps"] = int(grab("Steps") or 0)
    found["sampler"] = grab("Sampler")
    found["cfg"] = float(grab("CFG scale") or 0)
    found["seed"] = int(grab("Seed") or 0)
    size = grab("Size")
    if "x" in size:
        width, height = size.split("x", 1)
        found["width"] = int(width)
        found["height"] = int(height)
    found["model_hash"] = grab("Model hash")
    found["model"] = grab("Model")
    found["clip_skip"] = int(grab("Clip skip") or 0)
    return found


def embed_parameters(png: bytes, text: str) -> bytes:
    data = b"parameters\x00" + text.encode("latin-1", "replace")
    chunk = struct.pack(">I", len(data)) + b"tEXt" + data + struct.pack(">I", zlib.crc32(b"tEXt" + data) & 0xFFFFFFFF)
    marker = png.rfind(b"IEND")
    if marker < 4:
        raise ValueError("PNG has no IEND chunk.")
    start = marker - 4
    return png[:start] + chunk + png[start:]


def read_parameters(png: bytes) -> str:
    position = 8
    while position + 8 <= len(png):
        length = struct.unpack(">I", png[position : position + 4])[0]
        kind = png[position + 4 : position + 8]
        payload = png[position + 8 : position + 8 + length]
        if kind == b"tEXt" and payload.startswith(b"parameters\x00"):
            return payload.split(b"\x00", 1)[1].decode("latin-1", "replace")
        if kind == b"IEND":
            break
        position += 12 + length
    raise ValueError("PNG has no parameters chunk.")
