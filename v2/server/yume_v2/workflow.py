"""Build the Milestone 0 ComfyUI graph from v2/spec/txt2img_api.json."""

from __future__ import annotations

import json
from typing import Any

from yume_v2.config import CLIP_SKIP, spec_dir
from yume_v2.prompts import check_lora_count


def load_template() -> dict[str, Any]:
    path = spec_dir() / "txt2img_api.json"
    return json.loads(path.read_text(encoding="utf-8"))


def build_workflow(
    *,
    checkpoint_file: str,
    positive: str,
    negative: str,
    seed: int,
    steps: int,
    cfg: float,
    width: int,
    height: int,
    loras: list[dict[str, Any]] | None = None,
    clip_skip: int = CLIP_SKIP,
) -> dict[str, Any]:
    stack = list(loras or [])
    check_lora_count(len(stack))
    graph = load_template()
    graph["1"]["inputs"]["ckpt_name"] = checkpoint_file
    graph["2"]["inputs"]["stop_at_clip_layer"] = -abs(int(clip_skip or CLIP_SKIP))
    graph["3"]["inputs"]["text"] = positive
    graph["4"]["inputs"]["text"] = negative
    graph["5"]["inputs"]["width"] = int(width)
    graph["5"]["inputs"]["height"] = int(height)
    graph["6"]["inputs"]["seed"] = int(seed)
    graph["6"]["inputs"]["steps"] = int(steps)
    graph["6"]["inputs"]["cfg"] = float(cfg)
    graph["6"]["inputs"]["sampler_name"] = "euler_ancestral"
    graph["6"]["inputs"]["scheduler"] = "normal"
    graph.pop("10", None)
    if not stack:
        graph["3"]["inputs"]["clip"] = ["2", 0]
        graph["4"]["inputs"]["clip"] = ["2", 0]
        graph["6"]["inputs"]["model"] = ["1", 0]
        return graph
    prev_model: list[Any] = ["1", 0]
    prev_clip: list[Any] = ["2", 0]
    last = "10"
    for index, lora in enumerate(stack):
        node = str(10 + index)
        weight = float(lora.get("weight") or 0.8)
        graph[node] = {
            "class_type": "LoraLoader",
            "inputs": {
                "model": prev_model,
                "clip": prev_clip,
                "lora_name": lora["filename"],
                "strength_model": weight,
                "strength_clip": weight,
            },
        }
        prev_model = [node, 0]
        prev_clip = [node, 1]
        last = node
    graph["3"]["inputs"]["clip"] = [last, 1]
    graph["4"]["inputs"]["clip"] = [last, 1]
    graph["6"]["inputs"]["model"] = [last, 0]
    return graph
