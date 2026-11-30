"""GPU smoke test for Milestone 0.

CPU/CI: `python tests/smoke.py` uses the mock engine and checks the API contract.
Live GPU: set YUME_BASE_URL and YUME_API_KEY. Compare a saved reference with
YUME_REFERENCE_A so 4090 runs are not compared with the home PC.
Thresholds are starting values (YUME_PHASH_MAX, YUME_MEAN_MIN, YUME_MEAN_MAX, YUME_STD_MIN).
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("YUME_MOCK", "1")
os.environ.setdefault("YUME_API_KEY", "test-key")
os.environ.setdefault("YUME_MOCK_STEP_S", "0.05")

from fastapi.testclient import TestClient

from yume_v2.auth import outbound_headers
from yume_v2.config import (
    MOMO_FILENAME,
    MOMO_SHA256,
    MOMO_TRIGGERS,
    MOMO_VERSION_ID,
    MOMO_WEIGHT,
    NEGATIVE,
    PHASH_MAX,
    QUALITY,
    WAI_FILENAME,
    WAI_SHA256,
    WAI_VERSION_ID,
)
from yume_v2.engine import MockEngine
from yume_v2.imageutil import close_enough, hash_distance, not_blank
from yume_v2.main import create_app
from yume_v2.metadata import parse_parameters, read_parameters
from yume_v2.models import ModelCache

POSITIVE = "1girl, solo, long hair, smile, school uniform, cherry blossoms, outdoors"
ROOT = Path(__file__).resolve().parents[1]


def _headers() -> dict[str, str]:
    return outbound_headers()


def _wait(read, job_id: str) -> dict:
    view = {}
    for _ in range(80):
        view = read(job_id)
        if view["status"] in {"done", "failed", "cancelled"}:
            return view
        time.sleep(0.05)
    return view


def _momo_lora() -> dict:
    return {
        "name": "Momo",
        "filename": MOMO_FILENAME,
        "weight": MOMO_WEIGHT,
        "triggers": MOMO_TRIGGERS,
        "versionId": int(MOMO_VERSION_ID),
        "sha256": MOMO_SHA256,
        "minor": True,
    }


def _png(client, job_id: str, headers: dict[str, str]) -> bytes:
    response = client.get(f"/jobs/{job_id}/image", headers=headers)
    assert response.status_code == 200, response.text
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"
    return response.content


def run_mock() -> None:
    started = time.time()
    folder = Path(tempfile.mkdtemp(prefix="yume-smoke-"))
    cache = ModelCache(folder)
    path = cache.path_for(WAI_VERSION_ID, WAI_SHA256, WAI_FILENAME, "checkpoint")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"wai")
    before = cache.bytes_downloaded
    client = TestClient(create_app(MockEngine(), cache))
    headers = _headers()
    health = client.get("/health", headers=headers)
    assert health.status_code == 200, health.text
    body = health.json()
    assert body["version"] and body["checkpoint"]["versionId"] == WAI_VERSION_ID
    assert "loras" in body and "free_vram_mb" in body
    payload = {"prompt": POSITIVE, "seed": 12345, "steps": 4, "width": 64, "height": 80}

    def read(job_id: str) -> dict:
        return client.get(f"/jobs/{job_id}", headers=headers).json()

    first = _wait(read, client.post("/jobs", headers=headers, json=payload).json()["id"])
    second = _wait(read, client.post("/jobs", headers=headers, json=payload).json()["id"])
    assert first["status"] == "done" and second["status"] == "done", (first, second)
    assert "image_base64" not in first
    png_a = _png(client, first["id"], headers)
    parsed = parse_parameters(read_parameters(png_a))
    assert parsed["seed"] == 12345 and parsed["sampler"] == "Euler a" and parsed["cfg"] == 5.5
    assert QUALITY in parsed["positive"] and parsed["negative"] == NEGATIVE
    assert close_enough(png_a, _png(client, second["id"], headers), PHASH_MAX), hash_distance(png_a, _png(client, second["id"], headers))
    ok, mean, std = not_blank(png_a)
    assert ok, (mean, std)
    if MOMO_VERSION_ID:
        lora = _momo_lora()
        lora_path = cache.path_for(int(MOMO_VERSION_ID), MOMO_SHA256, MOMO_FILENAME, "lora")
        lora_path.parent.mkdir(parents=True, exist_ok=True)
        lora_path.write_bytes(b"momo")
        run_b = _wait(read, client.post("/jobs", headers=headers, json={**payload, "loras": [lora]}).json()["id"])
        assert run_b["status"] == "done", run_b
        assert MOMO_TRIGGERS in run_b["parameters"]
    else:
        print("Run B skipped: MOMO_LORA_VERSION_ID is empty.")
    os.environ["YUME_MOCK_STEP_S"] = "0.05"
    long = client.post("/jobs", headers=headers, json={**payload, "steps": 60, "seed": 7}).json()
    while read(long["id"])["step"] < 5:
        time.sleep(0.02)
    t0 = time.time()
    client.post(f"/jobs/{long['id']}/cancel", headers=headers)
    cancelled = read(long["id"])
    while cancelled["status"] not in {"cancelled", "done", "failed"} and time.time() - t0 < 2:
        time.sleep(0.02)
        cancelled = read(long["id"])
    assert cancelled["status"] == "cancelled" and time.time() - t0 < 2
    follow = _wait(read, client.post("/jobs", headers=headers, json={**payload, "steps": 1, "seed": 9}).json()["id"])
    assert follow["status"] == "done"
    assert cache.bytes_downloaded - before == 0
    reference = os.environ.get("YUME_REFERENCE_A", "")
    if reference:
        distance = hash_distance(png_a, Path(reference).read_bytes())
        assert distance <= PHASH_MAX, distance
    print(f"smoke ok in {time.time() - started:.1f}s (mock). cold start and s/it need a GPU run.")


def run_live(base: str) -> None:
    import json
    import urllib.error
    import urllib.request

    headers = _headers()
    root = base.rstrip("/")

    def request(method: str, path: str, payload: dict | None = None, timeout: int = 20) -> dict:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(root + path, data=data, method=method, headers={**headers, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except TimeoutError as exc:
            raise AssertionError(f"{method} {path} timed out after {timeout}s") from exc
        except urllib.error.URLError as exc:
            raise AssertionError(f"{method} {path} failed after {timeout}s: {exc}") from exc
        return json.loads(raw) if raw else {}

    def read(job_id: str) -> dict:
        return request("GET", f"/jobs/{job_id}", timeout=20)

    def png(job_id: str) -> bytes:
        req = urllib.request.Request(root + f"/jobs/{job_id}/image", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                body = response.read()
        except TimeoutError as exc:
            raise AssertionError(f"GET /jobs/{job_id}/image timed out after 60s") from exc
        except urllib.error.URLError as exc:
            raise AssertionError(f"GET /jobs/{job_id}/image failed after 60s: {exc}") from exc
        if body[:8] != b"\x89PNG\r\n\x1a\n":
            raise AssertionError(f"GET /jobs/{job_id}/image did not return a PNG")
        return body

    started = time.time()
    health = request("GET", "/health")
    assert health.get("version") and health.get("checkpoint") and "loras" in health and "free_vram_mb" in health, health
    print("health", health.get("reason"), "vram", health.get("free_vram_mb"))
    deadline = time.time() + 45 * 60
    while not health.get("ready") and time.time() < deadline:
        time.sleep(10)
        health = request("GET", "/health")
        print("waiting", health.get("reason"))
    assert health.get("ready"), health
    cold = time.time() - started
    payload = {"prompt": POSITIVE, "seed": 12345, "steps": 28, "width": 896, "height": 1152}
    draw_started = time.time()
    first = _wait(read, request("POST", "/jobs", payload)["id"])
    assert first["status"] == "done", first
    draw_s = time.time() - draw_started
    assert "image_base64" not in first
    png_a = png(first["id"])
    parsed = parse_parameters(read_parameters(png_a))
    assert parsed["seed"] == 12345 and parsed["sampler"] == "Euler a" and parsed["cfg"] == 5.5
    assert QUALITY in parsed["positive"] and parsed["negative"] == NEGATIVE
    ok, mean, std = not_blank(png_a)
    assert ok, (mean, std)
    reference = os.environ.get("YUME_REFERENCE_A", "")
    if reference:
        distance = hash_distance(png_a, Path(reference).read_bytes())
        print("reference distance", distance)
        assert distance <= PHASH_MAX, distance
    else:
        second = _wait(read, request("POST", "/jobs", payload)["id"])
        assert second["status"] == "done", second
        distance = hash_distance(png_a, png(second["id"]))
        print("rerun distance", distance)
        assert distance <= PHASH_MAX, distance
    if MOMO_VERSION_ID:
        run_b = _wait(read, request("POST", "/jobs", {**payload, "loras": [_momo_lora()]})["id"])
        assert run_b["status"] == "done", run_b
        assert MOMO_TRIGGERS in run_b["parameters"]
    else:
        print("Run B skipped: MOMO_LORA_VERSION_ID is empty.")
    long = request("POST", "/jobs", {**payload, "steps": 60, "seed": 7})
    progress_deadline = time.time() + 180
    while read(long["id"]).get("step", 0) < 5:
        if time.time() > progress_deadline:
            raise AssertionError(f"job {long['id']} never reached step 5; last view had no moving progress")
        time.sleep(0.5)
    t0 = time.time()
    request("POST", f"/jobs/{long['id']}/cancel")
    cancelled = read(long["id"])
    while cancelled["status"] not in {"cancelled", "done", "failed"} and time.time() - t0 < 2:
        time.sleep(0.1)
        cancelled = read(long["id"])
    assert cancelled["status"] == "cancelled" and time.time() - t0 < 2, cancelled
    print(f"smoke ok cold_start_s={cold:.1f} draw_s={draw_s:.1f} s_per_step={draw_s / 28:.2f}")


def main() -> None:
    live = os.environ.get("YUME_BASE_URL", "").strip()
    if not live:
        run_mock()
        return
    run_live(live)


if __name__ == "__main__":
    main()
