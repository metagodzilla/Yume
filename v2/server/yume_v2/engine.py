"""ComfyUI driver. YUME_MOCK draws a deterministic PNG and never starts ComfyUI."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.request
import uuid
from typing import Any, Callable

from yume_v2.config import COMFY_COMMIT, mock_mode
from yume_v2.imageutil import solid_png
from yume_v2.metadata import embed_parameters

_LOG = logging.getLogger("yume.v2.engine")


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


def progress_step(message: Any, prompt_id: str | None) -> tuple[int, int] | None:
    """Read one ComfyUI progress message. Returns the sampler step, not a stuck 1."""
    if isinstance(message, bytes):
        return None
    if isinstance(message, str):
        try:
            message = json.loads(message)
        except json.JSONDecodeError:
            return None
    if not isinstance(message, dict) or message.get("type") != "progress":
        return None
    data = message.get("data") or {}
    owner = data.get("prompt_id")
    if prompt_id and owner and owner != prompt_id:
        return None
    try:
        value = int(data.get("value") or 0)
        total = int(data.get("max") or 0)
    except (TypeError, ValueError):
        return None
    if value <= 0 or total <= 0:
        return None
    return min(value, total), total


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
        client_id = uuid.uuid4().hex
        prompt_box: dict[str, str | None] = {"id": None}
        done = threading.Event()
        listener = threading.Thread(
            target=self._listen,
            args=(client_id, prompt_box, on_step, cancel, done),
            name="yume-v2-progress",
            daemon=True,
        )
        listener.start()
        try:
            payload = json.dumps({"prompt": job["workflow"], "client_id": client_id}).encode("utf-8")
            request = urllib.request.Request(self.base + "/prompt", data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=30) as response:
                submitted = json.loads(response.read().decode("utf-8"))
            prompt_id = submitted["prompt_id"]
            prompt_box["id"] = prompt_id
            while True:
                if cancel.is_set():
                    self.interrupt()
                    raise Cancelled()
                with urllib.request.urlopen(self.base + f"/history/{prompt_id}", timeout=5) as response:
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
                    return embed_parameters(raw, job["parameters"])
                time.sleep(0.25)
        finally:
            done.set()

    def _listen(
        self,
        client_id: str,
        prompt_box: dict[str, str | None],
        on_step: Callable[[int, int], None],
        cancel: threading.Event,
        done: threading.Event,
    ) -> None:
        """Follow ComfyUI's websocket progress messages for this client."""
        try:
            import websocket
        except ImportError:
            _LOG.warning("websocket-client is not installed, so step progress will stay at 0 until the picture is done")
            return
        url = self.base.replace("https://", "wss://").replace("http://", "ws://") + f"/ws?clientId={client_id}"
        try:
            socket = websocket.create_connection(url, timeout=10)
        except Exception as exc:  # noqa: BLE001 - history polling still finishes the job
            _LOG.warning("progress listen failed: %s", exc)
            return
        socket.settimeout(0.5)
        try:
            while not done.is_set() and not cancel.is_set():
                try:
                    raw = socket.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                except Exception as exc:  # noqa: BLE001 - stop polling a dead socket
                    _LOG.warning("progress listen ended: %s", exc)
                    return
                parsed = progress_step(raw, prompt_box.get("id"))
                if parsed:
                    on_step(*parsed)
        finally:
            try:
                socket.close()
            except Exception:
                return None


def make_engine() -> Engine:
    if mock_mode():
        return MockEngine()
    return ComfyEngine()
