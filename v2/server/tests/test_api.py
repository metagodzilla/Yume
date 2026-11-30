import os
import time
from pathlib import Path

os.environ["YUME_MOCK"] = "1"
os.environ["YUME_API_KEY"] = "test-key"
os.environ["YUME_MOCK_STEP_S"] = "0"

from fastapi.testclient import TestClient

from yume_v2.auth import outbound_headers
from yume_v2.config import WAI_FILENAME, WAI_SHA256, WAI_VERSION_ID
from yume_v2.engine import MockEngine
from yume_v2.main import create_app
from yume_v2.metadata import read_parameters
from yume_v2.models import ModelCache


def _client(tmp_path: Path) -> TestClient:
    cache = ModelCache(tmp_path)
    path = cache.path_for(WAI_VERSION_ID, WAI_SHA256, WAI_FILENAME, "checkpoint")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"wai")
    return TestClient(create_app(MockEngine(), cache))


def test_smoke_can_pass_the_salad_gateway_without_logging_keys(monkeypatch) -> None:
    monkeypatch.setenv("YUME_API_KEY", "app-secret")
    monkeypatch.delenv("SALAD_GATEWAY_KEY", raising=False)
    assert outbound_headers() == {"X-Api-Key": "app-secret"}
    monkeypatch.setenv("SALAD_GATEWAY_KEY", "gateway-secret")
    headers = outbound_headers()
    assert headers["X-Api-Key"] == "app-secret"
    assert headers["Salad-Api-Key"] == "gateway-secret"
    logged = " ".join(headers)
    assert "app-secret" not in logged and "gateway-secret" not in logged


def test_jobs_need_a_key_and_health_reports_the_checkpoint(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.get("/health").status_code == 200
    assert client.post("/jobs", json={"prompt": "1girl"}).status_code == 401
    headers = {"X-Api-Key": "test-key"}
    health = client.get("/health", headers=headers)
    assert health.status_code == 200, health.text
    body = health.json()
    assert body["version"] and body["comfyui"] and body["checkpoint"]["versionId"] == WAI_VERSION_ID
    assert "loras" in body and "free_vram_mb" in body and body["ready"] is True


def _wait(client: TestClient, job_id: str, headers: dict[str, str]) -> dict:
    view = {}
    for _ in range(50):
        view = client.get(f"/jobs/{job_id}", headers=headers).json()
        if view["status"] in {"done", "failed", "cancelled"}:
            return view
        time.sleep(0.02)
    return view


def test_a_job_embeds_settings_and_the_same_seed_matches(tmp_path: Path) -> None:
    client = _client(tmp_path)
    headers = {"Authorization": "Bearer test-key"}
    payload = {
        "prompt": "1girl, solo, long hair, smile, school uniform, cherry blossoms, outdoors",
        "seed": 12345,
        "width": 64,
        "height": 64,
        "steps": 2,
    }
    first = _wait(client, client.post("/jobs", headers=headers, json=payload).json()["id"], headers)
    second = _wait(client, client.post("/jobs", headers=headers, json=payload).json()["id"], headers)
    assert first["status"] == "done" and second["status"] == "done"
    assert first["seed"] == 12345
    assert "image_base64" not in first
    left = client.get(f"/jobs/{first['id']}/image", headers=headers).content
    right = client.get(f"/jobs/{second['id']}/image", headers=headers).content
    assert read_parameters(left) == first["parameters"]
    assert left == right
    assert "masterpiece, best quality, amazing quality" in first["parameters"]


def test_cancel_frees_the_queue(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("YUME_MOCK_STEP_S", "0.05")
    client = _client(tmp_path)
    headers = {"X-Api-Key": "test-key"}
    started = client.post("/jobs", headers=headers, json={"prompt": "1girl", "steps": 60, "seed": 1, "width": 32, "height": 32}).json()
    deadline = time.time() + 2
    while time.time() < deadline:
        view = client.get(f"/jobs/{started['id']}", headers=headers).json()
        if view["step"] >= 5:
            break
        time.sleep(0.02)
    cancelled_at = time.time()
    cancelled = client.post(f"/jobs/{started['id']}/cancel", headers=headers).json()
    deadline = time.time() + 2
    while cancelled["status"] not in {"cancelled", "done", "failed"} and time.time() < deadline:
        cancelled = client.get(f"/jobs/{started['id']}", headers=headers).json()
        time.sleep(0.02)
    assert cancelled["status"] == "cancelled"
    assert time.time() - cancelled_at < 2
    follow = _wait(client, client.post("/jobs", headers=headers, json={"prompt": "1girl", "steps": 1, "seed": 2, "width": 32, "height": 32}).json()["id"], headers)
    assert follow["status"] == "done"


def test_cancel_of_a_finished_job_returns_the_state(tmp_path: Path) -> None:
    client = _client(tmp_path)
    headers = {"X-Api-Key": "test-key"}
    done = _wait(client, client.post("/jobs", headers=headers, json={"prompt": "1girl", "steps": 1, "seed": 3, "width": 32, "height": 32}).json()["id"], headers)
    assert done["status"] == "done"
    assert "image_base64" not in done
    started = time.time()
    cancelled = client.post(f"/jobs/{done['id']}/cancel", headers=headers)
    assert time.time() - started < 1
    assert cancelled.status_code == 200
    body = cancelled.json()
    assert body["status"] == "done"
    assert body["detail"] == "The job is already done."
    assert "image_base64" not in body
    image = client.get(f"/jobs/{done['id']}/image", headers=headers)
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/png")
    assert image.content[:8] == b"\x89PNG\r\n\x1a\n"
