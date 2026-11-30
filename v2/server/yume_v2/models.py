"""Model cache keyed by Civitai versionId and SHA-256.

Downloads resume with HTTP Range. At most two run at once, and a checkpoint
is started ahead of LoRAs that are still waiting. The Civitai token is never logged.
"""

from __future__ import annotations

import hashlib
import heapq
import logging
import os
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from yume_v2.config import WAI_FILENAME, WAI_NAME, WAI_SHA256, WAI_VERSION_ID, civitai_token, model_root

_LOG = logging.getLogger("yume.models")
Opener = Callable[[urllib.request.Request], Any]


@dataclass(order=True)
class Download:
    priority: int
    version_id: int = field(compare=False)
    sha256: str = field(compare=False)
    filename: str = field(compare=False)
    kind: str = field(compare=False)


def redact(text: str) -> str:
    token = civitai_token()
    if token:
        text = text.replace(token, "***")
    return text


def cache_name(version_id: int, sha256: str, filename: str) -> str:
    safe = filename.replace("/", "_").replace("\\", "_")
    return f"{int(version_id)}_{sha256.lower()[:12]}_{safe}"


class DownloadQueue:
    def __init__(self, limit: int = 2) -> None:
        self.limit = limit
        self._cv = threading.Condition()
        self._heap: list[tuple[int, int, Download, dict[str, Any]]] = []
        self._seq = 0
        self._active = 0
        self._started: list[int] = []
        self._workers = 0

    @property
    def started_order(self) -> list[int]:
        with self._cv:
            return list(self._started)

    def run(self, item: Download, task: Callable[[], Any]) -> Any:
        box: dict[str, Any] = {}
        with self._cv:
            self._seq += 1
            heapq.heappush(self._heap, (item.priority, self._seq, item, box))
            box["task"] = task
            box["event"] = threading.Event()
            self._ensure_workers()
            self._cv.notify_all()
        box["event"].wait()
        if box.get("error"):
            raise box["error"]
        return box.get("result")

    def _ensure_workers(self) -> None:
        while self._workers < self.limit:
            self._workers += 1
            threading.Thread(target=self._worker, name=f"yume-v2-download-{self._workers}", daemon=True).start()

    def _worker(self) -> None:
        while True:
            with self._cv:
                while not self._heap or self._active >= self.limit:
                    self._cv.wait()
                _priority, _seq, item, box = heapq.heappop(self._heap)
                self._active += 1
                self._started.append(item.version_id)
            try:
                box["result"] = box["task"]()
            except Exception as exc:  # noqa: BLE001 - returned to the waiting caller
                box["error"] = exc
            finally:
                box["event"].set()
                with self._cv:
                    self._active -= 1
                    self._cv.notify_all()


class ModelCache:
    def __init__(self, root: Path | None = None, opener: Opener | None = None) -> None:
        self.root = root or model_root()
        self.opener = opener
        self.bytes_downloaded = 0
        self.queue = DownloadQueue(2)

    def path_for(self, version_id: int, sha256: str, filename: str, kind: str) -> Path:
        folder = self.root / ("checkpoints" if kind == "checkpoint" else "loras")
        folder.mkdir(parents=True, exist_ok=True)
        return folder / cache_name(version_id, sha256, filename)

    def has(self, version_id: int, sha256: str, filename: str, kind: str) -> bool:
        path = self.path_for(version_id, sha256, filename, kind)
        return path.is_file() and path.stat().st_size > 0

    def ensure(self, version_id: int, sha256: str, filename: str, kind: str) -> tuple[Path, int]:
        path = self.path_for(version_id, sha256, filename, kind)
        if path.is_file() and path.stat().st_size > 0:
            _LOG.info("cache hit versionId=%s bytes_downloaded=0", version_id)
            return path, 0
        priority = 0 if kind == "checkpoint" else 1

        def task() -> tuple[Path, int]:
            if path.is_file() and path.stat().st_size > 0:
                return path, 0
            written = self._download(version_id, sha256, path)
            return path, written

        return self.queue.run(Download(priority, version_id, sha256, filename, kind), task)

    def _download(self, version_id: int, sha256: str, dest: Path) -> int:
        token = civitai_token()
        url = f"https://civitai.com/api/download/models/{int(version_id)}"
        if token:
            url = f"{url}?token={token}"
        _LOG.info("download versionId=%s", version_id)
        partial = dest.with_suffix(dest.suffix + ".part")
        done = partial.stat().st_size if partial.exists() else 0
        headers = {"User-Agent": "yume-v2"}
        if done:
            headers["Range"] = f"bytes={done}-"
        request = urllib.request.Request(url, headers=headers)
        opener = self.opener or (lambda req: urllib.request.urlopen(req, timeout=60))
        try:
            response = opener(request)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Civitai download failed with HTTP {exc.code}.") from exc
        status = int(getattr(response, "status", 200) or 200)
        mode = "ab" if status == 206 and done else "wb"
        if mode == "wb":
            done = 0
        written = 0
        with response, partial.open(mode) as handle:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                handle.write(chunk)
                written += len(chunk)
                done += len(chunk)
        digest = hashlib.sha256(partial.read_bytes()).hexdigest()
        if sha256 and digest.lower() != sha256.lower():
            partial.unlink(missing_ok=True)
            raise RuntimeError(f"Download hash for versionId {version_id} does not match Civitai.")
        partial.replace(dest)
        self.bytes_downloaded += written
        _LOG.info("download versionId=%s bytes_downloaded=%s", version_id, written)
        return written


def wai_record() -> dict[str, Any]:
    return {
        "versionId": WAI_VERSION_ID,
        "name": WAI_NAME,
        "filename": WAI_FILENAME,
        "sha256": WAI_SHA256,
        "kind": "checkpoint",
    }


def installed_names(root: Path | None = None) -> list[str]:
    base = root or model_root()
    names: list[str] = []
    for folder in ("checkpoints", "loras"):
        path = base / folder
        if not path.is_dir():
            continue
        names.extend(sorted(item.name for item in path.iterdir() if item.is_file() and not item.name.endswith(".part")))
    return names
