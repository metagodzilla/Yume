"""Milestone 0 defaults. WAI-illustrious settings from the generation spec."""

from __future__ import annotations

import os
from pathlib import Path

API_VERSION = "2.0.0-m0"
COMFY_COMMIT = "a277b5bf213e8a44fa34817b7770b54f86ef4cea"
COMFY_TAG = "v0.46.0"

WAI_VERSION_ID = 2883731
WAI_NAME = "WAI-illustrious-SDXL"
WAI_FILENAME = "WAI-Nsfw-Illustrious-17.safetensors"
WAI_SHA256 = "F116B0C78FF441467B0CDC8F1936E1ED18EA31E9997C7B132B1B8DB533F0BD04"

WIDTH = 896
HEIGHT = 1152
STEPS = 28
CFG = 5.5
SAMPLER_NAME = "euler_ancestral"
SCHEDULER = "normal"
SAMPLER_LABEL = "Euler a"
CLIP_SKIP = 2
QUALITY = "masterpiece, best quality, amazing quality"
NEGATIVE = "bad quality, worst quality, worst detail, sketch, censor"
MAX_LORAS = 10

# Starting values from the smoke spec. Override without a code change.
PHASH_MAX = int(os.environ.get("YUME_PHASH_MAX", "4"))
MEAN_MIN = float(os.environ.get("YUME_MEAN_MIN", "20"))
MEAN_MAX = float(os.environ.get("YUME_MEAN_MAX", "235"))
STD_MIN = float(os.environ.get("YUME_STD_MIN", "15"))

# The old catalog does not contain a real Momo LoRA. See v2/spec/SPEC.md.
MOMO_VERSION_ID = os.environ.get("MOMO_LORA_VERSION_ID", "").strip()
MOMO_SHA256 = os.environ.get("MOMO_LORA_SHA256", "").strip()
MOMO_TRIGGERS = os.environ.get("MOMO_LORA_TRIGGERS", "momo").strip()
MOMO_WEIGHT = 0.8


def spec_dir() -> Path:
    override = os.environ.get("YUME_SPEC_DIR", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "spec"


def model_root() -> Path:
    return Path(os.environ.get("YUME_MODEL_DIR", "/models"))


def api_key() -> str:
    return os.environ.get("YUME_API_KEY", "").strip()


def civitai_token() -> str:
    return os.environ.get("CIVITAI_TOKEN", "").strip()


def mock_mode() -> bool:
    return os.environ.get("YUME_MOCK", "").strip().lower() in {"1", "true", "yes"}
