import json
import threading
import time

from yume_v2.engine import ComfyEngine, progress_step
from yume_v2.imageutil import solid_png
from yume_v2.metadata import embed_parameters


def test_progress_messages_advance_past_the_first_step() -> None:
    frames = [
        json.dumps({"type": "progress", "data": {"value": 1, "max": 28, "prompt_id": "job"}}),
        json.dumps({"type": "progress", "data": {"value": 2, "max": 28, "prompt_id": "job"}}),
        json.dumps({"type": "progress", "data": {"value": 5, "max": 28, "prompt_id": "job"}}),
        json.dumps({"type": "progress", "data": {"value": 6, "max": 28, "prompt_id": "other"}}),
        b"\x01preview",
    ]
    seen = [progress_step(frame, "job") for frame in frames]
    assert seen == [(1, 28), (2, 28), (5, 28), None, None]


def test_generate_reports_each_comfy_progress_step(monkeypatch) -> None:
    engine = ComfyEngine("http://comfy")
    seen: list[int] = []

    def listen(client_id, prompt_box, on_step, cancel, done):  # noqa: ANN001
        for step in (1, 2, 5):
            on_step(step, 10)
        done.wait(2)

    monkeypatch.setattr(engine, "_listen", listen)
    png = solid_png(8, 8, 1)
    calls = {"history": 0}

    class Response:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    def urlopen(request, timeout=0):  # noqa: ANN001
        url = request.full_url if hasattr(request, "full_url") else request
        if url.endswith("/prompt"):
            return Response(json.dumps({"prompt_id": "job"}).encode())
        if "/history/" in url:
            calls["history"] += 1
            for _ in range(50):
                if len(seen) >= 3:
                    break
                time.sleep(0.01)
            if calls["history"] < 2:
                return Response(b"{}")
            return Response(json.dumps({"job": {"outputs": {"8": {"images": [{"filename": "a.png", "subfolder": "", "type": "output"}]}}}}).encode())
        if "/view" in url:
            return Response(png)
        raise AssertionError(url)

    monkeypatch.setattr("yume_v2.engine.urllib.request.urlopen", urlopen)
    job = {"workflow": {}, "parameters": "seed", "steps": 10, "step": 0}
    result = engine.generate(job, threading.Event(), lambda step, total: seen.append(step))
    assert seen[:3] == [1, 2, 5]
    assert result[:8] == b"\x89PNG\r\n\x1a\n"
    assert embed_parameters(png, "seed") == result
