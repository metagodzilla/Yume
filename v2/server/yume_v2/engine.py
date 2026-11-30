"""ComfyUI driver. YUME_MOCK draws a deterministic PNG and never starts ComfyUI."""

from __future__ import annotations

import os
import threading
import time
import urllib.request
from typing import Any, Callable

from yume_v2.config import COMFY_COMMIT, mock_mode
from yume_v2.imageutil import solid_png
from yume_v2.metadata import embed_parameters


class Engine:
    def health(self) -> dict[str, Any]:
        return {"comfyui": COMFY_COMMIT, "free_vram_mb": None, "ready": True, "reason": "Ready"}

    def generate(self, job: dict[str, Any], cancel: threading.Event, on_step: Callable[[int, int], None]) -> bytes:
        raise NotImplementedError

    def interrupt(self) -> None:
        return None


class MockEngine(Engine):
    def health(self) -> dict[str, Any]:
        return {"comfyui": COMFY_COMMIT, "free_vram_mb": 16000, "ready": True, "reason": "Mock engine is ready"}

    def generate(self, job: dict[str, Any], cancel: threading.Event, on_step: Callable[[int, int], None]) -> bytes:
        steps = int(job["steps"])
        for step in range(1, steps + 1):
            if cancel.is_set():
                raise Cancelled()
            on_step(step, steps)
            delay = float(os.environ.get("YUME_MOCK_STEP_S", "0") or 0)
            if delay:
                time.sleep(delay)
            if cancel.is_set():
                raise Cancelled()
        png = solid_png(int(job["width"]), int(job["height"]), int(job["seed"]))
        return embed_parameters(png, job["parameters"])


class Cancelled(Exception):
    pass


class ComfyEngine(Engine):
    def __init__(self, base_url: str | None = None) -> None:
        self.base = (base_url or os.environ.get("COMFY_URL") or "http://127.0.0.1:8188").rstrip("/")

    def health(self) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(self.base + "/system_stats", timeout=5) as response:
                import json

                body = json.loads(response.read().decode("utf-8"))
            devices = ((body.get("devices") or [{}])[0]) if isinstance(body, dict) else {}
            vram = devices.get("vram_free")
            free = int(vram) // (1024 * 1024) if isinstance(vram, int) else None
            return {"comfyui": COMFY_COMMIT, "free_vram_mb": free, "ready": True, "reason": "ComfyUI answered"}
        except Exception as exc:  # noqa: BLE001 - reported on /health
            return {"comfyui": COMFY_COMMIT, "free_vram_mb": None, "ready": False, "reason": f"ComfyUI is not ready: {exc}"}

    def interrupt(self) -> None:
        request = urllib.request.Request(self.base + "/interrupt", data=b"", method="POST")
        try:
            urllib.request.urlopen(request, timeout=5).read()
        except Exception:
            return None

    def generate(self, job: dict[str, Any], cancel: threading.Event, on_step: Callable[[int, int], None]) -> bytes:
        import json

        payload = json.dumps({"prompt": job["workflow"]}).encode("utf-8")
        request = urllib.request.Request(self.base + "/prompt", data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            submitted = json.loads(response.read().decode("utf-8"))
        prompt_id = submitted["prompt_id"]
        steps = int(job["steps"])
        while True:
            if cancel.is_set():
                self.interrupt()
                raise Cancelled()
            with urllib.request.urlopen(self.base + f"/history/{prompt_id}", timeout=30) as response:
                history = json.loads(response.read().decode("utf-8"))
            item = history.get(prompt_id) or {}
            if item.get("outputs"):
                images = []
                for node in item["outputs"].values():
                    images.extend(node.get("images") or [])
                if not images:
                    raise RuntimeError("ComfyUI finished without an image.")
                ref = images[0]
                query = f"/view?filename={ref['filename']}&subfolder={ref.get('subfolder') or ''}&type={ref.get('type') or 'output'}"
                with urllib.request.urlopen(self.base + query, timeout=60) as response:
                    raw = response.read()
                from yume_v2.metadata import embed_parameters

                return embed_parameters(raw, job["parameters"])
            on_step(min(steps, int(job.get("step") or 1)), steps)
            time.sleep(0.5)


def make_engine() -> Engine:
    if mock_mode():
        return MockEngine()
    return ComfyEngine()
