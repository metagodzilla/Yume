# Yume v2 – Milestone 0 generation spec

## Workflow (txt2img_api.json, ComfyUI API format)
- Checkpoint: WAI-illustrious-SDXL, Civitai versionId 2883731. Cache keyed by versionId + SHA-256; the API fills {{CHECKPOINT_FILE}} with the cached filename (don't hardcode).
- CLIP skip 2 = CLIPSetLastLayer stop_at_clip_layer -2, applied BEFORE LoRAs.
- LoRAs: the API builds a LoraLoader chain (nodes 10, 11, 12...), each taking model/clip from the previous one; the last one feeds CLIPTextEncode and KSampler. Zero LoRAs = wire node 1 model and node 2 clip directly. Max 10.
- Sampler: euler_ancestral / scheduler normal (= A1111 "Euler a"). Defaults: CFG 5.5, 28 steps, 896x1152. Seed -1 means random; always record the real seed.
- Prompt assembly order: Prompt, Clothes, Extra, LoRA trigger boxes, then Quality last. Join with ", ".
  - Default Quality: masterpiece, best quality, amazing quality
  - Default Negative: bad quality, worst quality, worst detail, sketch, censor
- Save: write A1111-style "parameters" PNG text chunk ourselves (SaveImage only stores ComfyUI JSON):
  `<positive>\nNegative prompt: <neg>\nSteps: 28, Sampler: Euler a, Schedule type: Automatic, CFG scale: 5.5, Seed: <seed>, Size: 896x1152, Model hash: <sha256[:10]>, Model: <name>, Clip skip: 2, Lora hashes: "<name>: <sha256[:12]>, ...", Version: yume-v2`
  Also include a Civitai resources list (versionIds) so Civitai links the checkpoint and LoRAs.

## GPU smoke test (must pass before every release)
Fixed job: positive "1girl, solo, long hair, smile, school uniform, cherry blossoms, outdoors" + default Quality; default Negative; seed 12345; 896x1152; Euler a; CFG 5.5; 28 steps; CLIP skip 2. Run A: no LoRA. Run B: Momo LoRA at 0.8 with its trigger words.
Pass if ALL:
1. Both jobs reach done; /health reports version, checkpoint, LoRAs, free VRAM.
2. PNG has a parameters chunk that parses back into the same settings (round-trip test).
3. Determinism: rerun A after a server restart, and the image must match the stored reference (perceptual hash distance <= 4; byte-exact isn't guaranteed across GPUs/driver versions, so compare 4090 vs 4090 and home vs home separately).
4. Not black or blank: mean pixel value between 20 and 235, std > 15.
5. Cancel: a submitted 60-step job, cancelled at step 5, ends as "cancelled" within 2s and frees the queue.
6. Restart with a warm cache: 0 bytes downloaded.
7. Timing logged (cold start, s/it); report it, but there's no pass mark yet.
The thresholds in 3 and 4 are starting values, not measured; tune them after the first real runs.

## Momo LoRA (run B)
The old server catalog (`server/yume_server/catalog.py` on `main`) does not list a Momo LoRA. The only Momo versionId in the old server is the test fixture `7701` in `server/tests/test_api.py`, which is not a Civitai model record and has no SHA-256. Run B therefore stays unset until `MOMO_LORA_VERSION_ID` (and optional `MOMO_LORA_SHA256`, `MOMO_LORA_TRIGGERS`) is provided. Smoke skips run B with that note when the id is missing.
