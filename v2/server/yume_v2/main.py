"""Small API in front of ComfyUI. The phone only submits a job and polls it."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from yume_v2.auth import require_key
from yume_v2.config import API_VERSION, COMFY_COMMIT, WAI_NAME, WAI_VERSION_ID
from yume_v2.engine import Engine, make_engine
from yume_v2.jobs import JobService
from yume_v2.models import ModelCache, installed_names, wai_record

_LOG = logging.getLogger("yume.v2")


class LoraIn(BaseModel):
    name: str = ""
    filename: str = ""
    weight: float = 0.8
    triggers: str = ""
    versionId: int | None = None
    sha256: str = ""
    minor: bool = False


class JobIn(BaseModel):
    id: str | None = None
    prompt: str = ""
    clothes: str = ""
    extra: str = ""
    quality: str = ""
    negative: str = ""
    width: int = 896
    height: int = 1152
    steps: int = 28
    cfg: float = 5.5
    seed: int = -1
    clip_skip: int = 2
    loras: list[LoraIn] = Field(default_factory=list)


def health_body(cache: ModelCache, engine: Engine) -> dict[str, Any]:
    record = wai_record()
    loaded = cache.has(record["versionId"], record["sha256"], record["filename"], "checkpoint")
    info = engine.health()
    loras = [name for name in installed_names(cache.root) if name != cache.path_for(record["versionId"], record["sha256"], record["filename"], "checkpoint").name]
    ready = bool(info.get("ready")) and loaded
    reason = str(info.get("reason") or "")
    if not loaded:
        ready = False
        reason = "WAI-illustrious-SDXL is not in the model cache yet."
    return {
        "version": API_VERSION,
        "comfyui": info.get("comfyui") or COMFY_COMMIT,
        "checkpoint": {"name": WAI_NAME, "versionId": WAI_VERSION_ID, "loaded": loaded, "file": record["filename"]},
        "loras": loras,
        "free_vram_mb": info.get("free_vram_mb"),
        "ready": ready,
        "reason": reason if not ready else "Ready",
    }


def create_app(engine: Engine | None = None, cache: ModelCache | None = None) -> FastAPI:
    import threading

    from yume_v2.config import mock_mode

    app = FastAPI(title="Seeyee Anime Studio", version=API_VERSION)
    service = JobService(engine or make_engine(), cache or ModelCache())
    app.state.jobs = service
    app.state.cache = service.cache
    app.state.engine = service.engine
    if engine is None and cache is None and not mock_mode():
        record = wai_record()

        def _prefetch() -> None:
            try:
                service.cache.ensure(record["versionId"], record["sha256"], record["filename"], "checkpoint")
            except Exception as exc:  # noqa: BLE001 - /ready reports the failure
                _LOG.error("checkpoint download failed: %s", exc)

        threading.Thread(target=_prefetch, name="yume-v2-wai", daemon=True).start()

    @app.get("/health")
    def health() -> dict[str, Any]:
        return health_body(app.state.cache, app.state.engine)

    @app.get("/ready")
    def ready() -> dict[str, Any]:
        body = health_body(app.state.cache, app.state.engine)
        if not body["ready"]:
            raise HTTPException(status_code=503, detail=str(body["reason"]))
        return body

    @app.post("/jobs")
    def create_job(body: JobIn, request: Request) -> dict[str, Any]:
        require_key(request)
        try:
            return service.submit(body.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/jobs/{job_id}")
    def read_job(job_id: str, request: Request) -> dict[str, Any]:
        require_key(request)
        try:
            return service.view(job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="No job with that id.") from exc

    @app.get("/jobs/{job_id}/image")
    def read_image(job_id: str, request: Request) -> Response:
        require_key(request)
        try:
            png = service.image(job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="No job with that id.") from exc
        except LookupError as exc:
            raise HTTPException(status_code=409, detail=f"The picture is not ready ({exc}).") from exc
        return Response(content=png, media_type="image/png")

    @app.post("/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, request: Request) -> dict[str, Any]:
        require_key(request)
        try:
            return service.cancel(job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="No job with that id.") from exc

    return app


app = create_app()
