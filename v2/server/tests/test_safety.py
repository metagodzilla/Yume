from fastapi.testclient import TestClient

from yume_v2.config import MOMO_FILENAME, MOMO_SHA256, MOMO_TRIGGERS, MOMO_VERSION_ID
from yume_v2.main import create_app
from yume_v2.safety import refuse_minor_sexual


def _momo(**extra: object) -> dict:
    return {
        "name": "Momo",
        "filename": MOMO_FILENAME,
        "versionId": int(MOMO_VERSION_ID),
        "sha256": MOMO_SHA256,
        "triggers": MOMO_TRIGGERS,
        "weight": 0.8,
        **extra,
    }


def test_momo_refuses_nude_and_a_clean_prompt_is_allowed() -> None:
    clean = {"prompt": "1girl, smile, school uniform", "loras": [_momo()]}
    refuse_minor_sexual(clean)
    nude = {"prompt": "1girl", "extra": "nude", "loras": [_momo()]}
    try:
        refuse_minor_sexual(nude)
    except ValueError as exc:
        assert "Momo is 16" in str(exc)
        assert "sexual or nude" in str(exc)
    else:
        raise AssertionError("nude Momo was queued")
    triggered = {"prompt": f"1girl, {MOMO_TRIGGERS}, nsfw"}
    try:
        refuse_minor_sexual(triggered)
    except ValueError as exc:
        assert "Momo is 16" in str(exc)
    else:
        raise AssertionError("trigger plus nsfw was queued")
    adult = {"prompt": "1girl, nude", "loras": [{"name": "Ribbon", "minor": False}]}
    refuse_minor_sexual(adult)
    other = {"prompt": "1girl, nude", "loras": [{"name": "Aoi", "minor": True}]}
    try:
        refuse_minor_sexual(other)
    except ValueError as exc:
        assert "Aoi is a minor" in str(exc)
    else:
        raise AssertionError("minor flag was ignored")


def test_the_api_rejects_a_sexual_momo_job_before_queueing(tmp_path) -> None:  # noqa: ANN001
    import os
    from pathlib import Path

    from yume_v2.config import WAI_FILENAME, WAI_SHA256, WAI_VERSION_ID
    from yume_v2.engine import MockEngine
    from yume_v2.models import ModelCache

    os.environ["YUME_MOCK"] = "1"
    os.environ["YUME_API_KEY"] = "test-key"
    cache = ModelCache(Path(tmp_path))
    path = cache.path_for(WAI_VERSION_ID, WAI_SHA256, WAI_FILENAME, "checkpoint")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"wai")
    lora_path = cache.path_for(int(MOMO_VERSION_ID), MOMO_SHA256, MOMO_FILENAME, "lora")
    lora_path.parent.mkdir(parents=True, exist_ok=True)
    lora_path.write_bytes(b"momo")
    client = TestClient(create_app(MockEngine(), cache))
    headers = {"X-Api-Key": "test-key"}
    refused = client.post("/jobs", headers=headers, json={"prompt": "1girl, nude", "loras": [_momo()]})
    assert refused.status_code == 400
    assert "Momo is 16" in refused.json()["detail"]
    allowed = client.post("/jobs", headers=headers, json={"prompt": "1girl, smile", "loras": [_momo()], "steps": 1, "width": 32, "height": 32})
    assert allowed.status_code == 200
