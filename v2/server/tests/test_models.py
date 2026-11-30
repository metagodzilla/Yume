import hashlib
import threading
import time
from pathlib import Path

from yume_v2.models import Download, DownloadQueue, ModelCache, redact


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self._body = body
        self.status = status
        self._sent = False

    def read(self, size: int) -> bytes:
        if self._sent:
            return b""
        self._sent = True
        return self._body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_args: object) -> bool:
        return False


def test_download_checks_the_hash_and_a_warm_file_fetches_nothing(tmp_path: Path, caplog, monkeypatch) -> None:
    import logging

    caplog.set_level(logging.INFO)
    body = b"hello-weight"
    digest = hashlib.sha256(body).hexdigest()

    def opener(request):  # noqa: ANN001
        assert "secret-token" in request.full_url
        return FakeResponse(body)

    monkeypatch.setenv("CIVITAI_TOKEN", "secret-token")
    cache = ModelCache(tmp_path, opener=opener)
    path, written = cache.ensure(5, digest, "momo.safetensors", "lora")
    assert written == len(body) and path.read_bytes() == body
    again, second = cache.ensure(5, digest, "momo.safetensors", "lora")
    assert again == path and second == 0
    assert "secret-token" not in caplog.text
    assert f"download versionId=5 bytes_downloaded={len(body)}" in caplog.text
    assert "cache hit versionId=5 bytes_downloaded=0" in caplog.text


def test_token_is_not_logged_and_warm_cache_downloads_zero_bytes(tmp_path: Path, caplog) -> None:
    import logging
    import os

    caplog.set_level(logging.INFO)
    os.environ["CIVITAI_TOKEN"] = "secret-token"
    assert "secret-token" not in redact("download ?token=secret-token")
    cache = ModelCache(tmp_path)
    path = cache.path_for(2883731, "abc", "wai.safetensors", "checkpoint")
    path.write_bytes(b"weights")
    found, written = cache.ensure(2883731, "abc", "wai.safetensors", "checkpoint")
    assert found == path and written == 0
    assert "secret-token" not in caplog.text
    assert "cache hit versionId=2883731 bytes_downloaded=0" in caplog.text


def test_checkpoint_is_ahead_of_waiting_loras_and_only_two_run() -> None:
    import heapq

    waiting = [(1, 0, 11), (1, 1, 12), (0, 2, 2883731)]
    heapq.heapify(waiting)
    assert heapq.heappop(waiting)[2] == 2883731
    current = {"n": 0, "max": 0}
    lock = threading.Lock()
    gate = threading.Event()
    queue = DownloadQueue(2)

    def slow() -> None:
        with lock:
            current["n"] += 1
            current["max"] = max(current["max"], current["n"])
        gate.wait(2)
        with lock:
            current["n"] -= 1

    threads = [threading.Thread(target=lambda: queue.run(Download(1, index, "abc", "f.safetensors", "lora"), slow)) for index in range(4)]
    for thread in threads:
        thread.start()
    time.sleep(0.2)
    assert current["max"] == 2
    gate.set()
    for thread in threads:
        thread.join(3)
