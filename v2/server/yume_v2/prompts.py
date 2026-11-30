"""Prompt assembly. Quality is always last."""

from __future__ import annotations

from yume_v2.config import MAX_LORAS, NEGATIVE, QUALITY


def assemble_positive(prompt: str, clothes: str = "", extra: str = "", triggers: list[str] | None = None, quality: str = "") -> str:
    parts = [prompt, clothes, extra, *(triggers or []), quality or QUALITY]
    return ", ".join(part.strip() for part in parts if part and part.strip())


def negative_text(negative: str = "") -> str:
    return (negative or NEGATIVE).strip()


def check_lora_count(count: int) -> None:
    if count > MAX_LORAS:
        raise ValueError(f"You can use up to {MAX_LORAS} LoRAs.")
