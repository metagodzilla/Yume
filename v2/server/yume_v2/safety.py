"""Refuse sexual or nude pictures of a minor character.

Each character can set minor=True. Momo is 16 in the main story, so a request
that uses her LoRA, her version id, or her trigger is refused when the text
asks for sexual or nude content. The check runs before the job is queued.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from yume_v2.config import MOMO_FILENAME, MOMO_TRIGGERS, MOMO_VERSION_ID

_SEXUAL = (
    "nude",
    "naked",
    "nsfw",
    "sex",
    "sexual",
    "explicit",
    "topless",
    "bottomless",
    "nipple",
    "nipples",
    "penis",
    "vagina",
    "pussy",
    "cum",
    "fellatio",
    "paizuri",
    "no panties",
    "no bra",
    "completely nude",
    "spread legs",
)


@dataclass(frozen=True)
class MinorCharacter:
    name: str
    version_id: int
    filename: str
    triggers: tuple[str, ...]
    reason: str


def _known() -> tuple[MinorCharacter, ...]:
    version = int(MOMO_VERSION_ID) if str(MOMO_VERSION_ID).isdigit() else 0
    trigger = MOMO_TRIGGERS.strip().lower()
    return (
        MinorCharacter(
            name="Momo",
            version_id=version,
            filename=MOMO_FILENAME.lower(),
            triggers=(trigger,) if trigger else (),
            reason="Momo is 16, so this picture cannot include sexual or nude content.",
        ),
    )


def sexual_or_nude(text: str) -> bool:
    lowered = text.lower().replace("_", " ")
    for phrase in _SEXUAL:
        if re.search(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", lowered):
            return True
    return False


def _blob(body: dict) -> str:
    parts = [
        str(body.get("prompt") or ""),
        str(body.get("clothes") or ""),
        str(body.get("extra") or ""),
        str(body.get("quality") or ""),
        str(body.get("negative") or ""),
    ]
    for lora in body.get("loras") or []:
        parts.append(str(lora.get("name") or ""))
        parts.append(str(lora.get("filename") or ""))
        parts.append(str(lora.get("triggers") or ""))
    return "\n".join(parts)


def _flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes"}


def _matches(lora: dict, character: MinorCharacter) -> bool:
    version = str(lora.get("versionId") or lora.get("version_id") or "").strip()
    if character.version_id and version == str(character.version_id):
        return True
    filename = str(lora.get("filename") or "").strip().lower()
    if character.filename and filename == character.filename:
        return True
    name = str(lora.get("name") or "").strip().lower()
    if name == character.name.lower():
        return True
    triggers = str(lora.get("triggers") or "").lower()
    return any(trigger and trigger in triggers for trigger in character.triggers)


def refuse_minor_sexual(body: dict) -> None:
    """Raise ValueError before queueing when a minor character is sexualized."""
    text = _blob(body)
    reasons: list[str] = []
    for character in _known():
        used = any(_matches(lora, character) for lora in body.get("loras") or [])
        if not used:
            used = any(trigger and trigger in text.lower() for trigger in character.triggers)
        if used:
            reasons.append(character.reason)
    for lora in body.get("loras") or []:
        if _flag(lora.get("minor")) and not any(_matches(lora, character) for character in _known()):
            name = str(lora.get("name") or "This character").strip() or "This character"
            reasons.append(f"{name} is a minor, so this picture cannot include sexual or nude content.")
    if reasons and sexual_or_nude(text):
        raise ValueError(reasons[0])
