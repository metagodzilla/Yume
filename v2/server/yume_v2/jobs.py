"""One GPU worker. The phone only submits and polls."""

from __future__ import annotations

import secrets
import threading
import time
import uuid
from typing import Any

from yume_v2.config import CFG, CLIP_SKIP, HEIGHT, NEGATIVE, QUALITY, STEPS, WAI_SHA256, WAI_VERSION_ID, WIDTH
from yume_v2.engine import Cancelled, Engine
from yume_v2.metadata import parameters_text
from yume_v2.models import ModelCache, wai_record
from yume_v2.prompts import assemble_positive, check_lora_count, negative_text
from yume_v2.safety import refuse_minor_sexual
from yume_v2.workflow import build_workflow


class JobService:
    def __init__(self, engine: Engine, cache: ModelCache | None = None) -> None:
        self.engine = engine
        self.cache = cache or ModelCache()
        self.jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._queue: list[str] = []
        self._running = False
        self._cancel: dict[str, threading.Event] = {}
        self._worker = threading.Thread(target=self._loop, name="yume-v2-jobs", daemon=True)
        self._worker.start()

    def submit(self, body: dict[str, Any]) -> dict[str, Any]:
        loras = list(body.get("loras") or [])
        check_lora_count(len(loras))
        refuse_minor_sexual(body)
        seed = int(body.get("seed") if body.get("seed") is not None else -1)
        if seed < 0:
            seed = secrets.randbelow(2**31 - 1)
        positive = assemble_positive(
            str(body.get("prompt") or ""),
            str(body.get("clothes") or ""),
            str(body.get("extra") or ""),
            [str(item.get("triggers") or "") for item in loras],
            str(body.get("quality") or QUALITY),
        )
        negative = negative_text(str(body.get("negative") or ""))
        steps = int(body.get("steps") or STEPS)
        job_id = str(body.get("id") or uuid.uuid4().hex[:12])
        with self._lock:
            existing = self.jobs.get(job_id)
            if existing:
                return self.view(job_id)
            job = {
                "id": job_id,
                "status": "queued",
                "progress": 0.0,
                "step": 0,
                "steps": steps,
                "seed": seed,
                "error": None,
                "image": None,
                "parameters": "",
                "prompt": positive,
                "negative": negative,
                "width": int(body.get("width") or WIDTH),
                "height": int(body.get("height") or HEIGHT),
                "cfg": float(body.get("cfg") or CFG),
                "clip_skip": int(body.get("clip_skip") or CLIP_SKIP),
                "loras": loras,
                "created": time.time(),
                "started": None,
                "seconds_per_step": None,
            }
            self.jobs[job_id] = job
            self._cancel[job_id] = threading.Event()
            self._queue.append(job_id)
        return self.view(job_id)

    def view(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                raise KeyError(job_id)
            eta = None
            if job["status"] == "running" and job["seconds_per_step"]:
                eta = int(job["seconds_per_step"] * max(0, job["steps"] - job["step"]))
            return {
                "id": job["id"],
                "status": job["status"],
                "progress": job["progress"],
                "step": job["step"],
                "steps": job["steps"],
                "seed": job["seed"],
                "error": job["error"],
                "eta_seconds": eta,
                "parameters": job["parameters"],
                "width": job["width"],
                "height": job["height"],
            }

    def image(self, job_id: str) -> bytes:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                raise KeyError(job_id)
            if job["status"] != "done" or not job["image"]:
                raise LookupError(job["status"])
            return job["image"]

    def cancel(self, job_id: str) -> dict[str, Any]:
        detail = None
        interrupt = False
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                raise KeyError(job_id)
            if job["status"] in {"done", "failed", "cancelled"}:
                detail = f"The job is already {job['status']}."
            else:
                self._cancel[job_id].set()
                if job["status"] == "queued":
                    job["status"] = "cancelled"
                    self._queue = [item for item in self._queue if item != job_id]
                else:
                    interrupt = True
        if interrupt:
            self.engine.interrupt()
        state = self.view(job_id)
        if detail:
            state["detail"] = detail
        return state

    def _loop(self) -> None:
        while True:
            job_id = None
            with self._lock:
                while self._queue:
                    candidate = self._queue.pop(0)
                    if self.jobs[candidate]["status"] == "queued":
                        job_id = candidate
                        self.jobs[candidate]["status"] = "running"
                        self.jobs[candidate]["started"] = time.time()
                        break
            if not job_id:
                time.sleep(0.02)
                continue
            try:
                self._run(job_id)
            except Exception as exc:  # noqa: BLE001 - stored on the job
                with self._lock:
                    job = self.jobs[job_id]
                    if job["status"] != "cancelled":
                        job["status"] = "failed"
                        job["error"] = str(exc) or "The picture could not be drawn."

    def _run(self, job_id: str) -> None:
        with self._lock:
            job = dict(self.jobs[job_id])
        record = wai_record()
        path, _downloaded = self.cache.ensure(record["versionId"], record["sha256"], record["filename"], "checkpoint")
        loras = []
        for lora in job["loras"]:
            version = int(lora.get("versionId") or 0)
            sha = str(lora.get("sha256") or "")
            filename = str(lora.get("filename") or lora.get("name") or "lora.safetensors")
            if version and sha:
                lora_path, _ = self.cache.ensure(version, sha, filename, "lora")
                filename = lora_path.name
            loras.append({**lora, "filename": filename})
        parameters = parameters_text(
            positive=job["prompt"],
            negative=job["negative"],
            steps=job["steps"],
            cfg=job["cfg"],
            seed=job["seed"],
            width=job["width"],
            height=job["height"],
            model_sha256=record["sha256"],
            loras=loras,
            checkpoint_id=WAI_VERSION_ID,
            clip_skip=job["clip_skip"],
        )
        workflow = build_workflow(
            checkpoint_file=path.name,
            positive=job["prompt"],
            negative=job["negative"],
            seed=job["seed"],
            steps=job["steps"],
            cfg=job["cfg"],
            width=job["width"],
            height=job["height"],
            loras=loras,
            clip_skip=job["clip_skip"],
        )
        with self._lock:
            self.jobs[job_id]["parameters"] = parameters
            self.jobs[job_id]["workflow"] = workflow
        started = time.time()

        def on_step(step: int, total: int) -> None:
            with self._lock:
                current = self.jobs[job_id]
                if current["status"] == "cancelled":
                    return
                current["step"] = step
                current["steps"] = total
                current["progress"] = step / total if total else 0
                elapsed = time.time() - started
                current["seconds_per_step"] = elapsed / step if step else None

        try:
            image = self.engine.generate(self.jobs[job_id], self._cancel[job_id], on_step)
        except Cancelled:
            with self._lock:
                self.jobs[job_id]["status"] = "cancelled"
            return
        with self._lock:
            current = self.jobs[job_id]
            if current["status"] == "cancelled" or self._cancel[job_id].is_set():
                current["status"] = "cancelled"
                return
            current["image"] = image
            current["status"] = "done"
            current["progress"] = 1.0
            current["step"] = current["steps"]
