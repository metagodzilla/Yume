# Seeyee Anime Studio

Image generation only. The phone sends a job. ComfyUI draws it. Application id `app.yume.studio`, so this build installs over old Yume. The launcher name is Seeyee Anime Studio.

Milestone 0 is the conductor API and a pinned ComfyUI image. The phone UI is the first set of screens (Create, Queue, Gallery, Characters, Settings).

## Server image

`ghcr.io/metagodzilla/yume-server:v2-m0.2` (`v2-m0` and `v2-m0.1` stay as they were published)

ComfyUI is pinned to `a277b5bf213e8a44fa34817b7770b54f86ef4cea` (`v0.46.0`). PyTorch is the CUDA 12.8 build (`2.7.1+cu128`).

| Name | Value |
| --- | --- |
| `YUME_API_KEY` | Required. Sent as `X-Api-Key`, `Salad-Api-Key`, or `Authorization: Bearer`. |
| `CIVITAI_TOKEN` | Required for the WAI download. Never printed in logs. |
| `YUME_MODEL_DIR` | Model cache. Default `/models`. Mount a volume here. |
| `PORT` | HTTP port. Default `8080`. |
| `COMFY_URL` | ComfyUI inside the container. Default `http://127.0.0.1:8188`. |
| `YUME_MOCK` | `1` draws without a GPU. Leave unset on Salad. |

Checkpoint: WAI-illustrious-SDXL, Civitai versionId `2883731`, SHA-256 `F116B0C78FF441467B0CDC8F1936E1ED18EA31E9997C7B132B1B8DB533F0BD04`. The first boot downloads it into `/models/checkpoints`. Later boots with that file download 0 bytes.

Probes:

- `GET /health` on port 8080. Always answers once the process is up. Includes version, ComfyUI commit, checkpoint, LoRAs, free VRAM, and `reason`.
- `GET /ready` on port 8080. Returns 200 only when the checkpoint is cached and ComfyUI answered. Otherwise 503 with `reason`. Use this as the readiness probe. Give the startup probe several minutes on a cold disk; the checkpoint is about 6.6 GB.

Jobs (`POST /jobs`, `GET /jobs/{id}`, `GET /jobs/{id}/image`, `POST /jobs/{id}/cancel`) require the API key. `GET /jobs/{id}` is the poll and does not include the picture. `GET /jobs/{id}/image` returns the PNG, including the parameters text.

## Smoke test from outside the container

From `v2/server`, with the repo's Python packages installed:

```bash
YUME_BASE_URL='https://YOUR-GATEWAY' YUME_API_KEY='the app key' SALAD_GATEWAY_KEY='the gateway key' python3 tests/smoke.py
```

`SALAD_GATEWAY_KEY` is only for the smoke client. It is sent as `Salad-Api-Key` and is not logged. `YUME_API_KEY` is still sent as `X-Api-Key`.

Run B uses the Momo LoRA by default: versionId `2319045`, SHA-256 `2646676879EC125B9C9B335196B62DCE9052CFDB29408F94B0E310C0F594F1A1`, trigger `momo koigasaki`. Override with `MOMO_LORA_VERSION_ID`, `MOMO_LORA_SHA256`, and `MOMO_LORA_TRIGGERS`. She is marked minor, so a sexual or nude prompt that uses her is refused. `YUME_REFERENCE_A` is a PNG from a previous run on the same GPU class. `YUME_PHASH_MAX` (default 4), `YUME_MEAN_MIN` (20), `YUME_MEAN_MAX` (235), and `YUME_STD_MIN` (15) are the starting thresholds.

Without `YUME_BASE_URL`, the script runs the mock engine on this machine.
