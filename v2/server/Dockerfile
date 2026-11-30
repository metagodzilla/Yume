# Seeyee Anime Studio conductor + pinned ComfyUI.
# Build from v2/:  docker build -f server/Dockerfile -t ghcr.io/metagodzilla/yume-server:v2-m0.2 .
FROM python:3.11-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

# CUDA 12.8 wheels so the same image can run on Blackwell (RTX 5070 Ti) and on Salad.
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu128

ARG COMFY_COMMIT=a277b5bf213e8a44fa34817b7770b54f86ef4cea
RUN git init /opt/ComfyUI \
    && git -C /opt/ComfyUI remote add origin https://github.com/comfyanonymous/ComfyUI.git \
    && git -C /opt/ComfyUI fetch --depth 1 origin ${COMFY_COMMIT} \
    && git -C /opt/ComfyUI checkout FETCH_HEAD \
    && pip install --no-cache-dir -r /opt/ComfyUI/requirements.txt \
    && pip install --no-cache-dir --force-reinstall torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu128

# Triton compiles cuda_utils on import. The slim base has no gcc, so ComfyUI died
# two seconds after boot on Salad. Keep the compiler in the runtime image.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential python3-dev && rm -rf /var/lib/apt/lists/*
ENV CC=gcc \
    CXX=g++

# Importing comfy_kitchen always loads its Triton backend. That decorates kernels
# at import time, and Triton then looks up a GPU driver. With a driver (Salad) it
# compiles cuda_utils and needs gcc. With no driver (this CI's --cpu run) Triton
# raises "0 active drivers" and the process dies before the server listens.
# Treat that as "Triton unavailable" so ComfyUI still boots. On a GPU the compile
# still runs, so the compiler above stays required.
RUN python - <<'PY'
from pathlib import Path
path = Path("/usr/local/lib/python3.11/site-packages/comfy_kitchen/backends/triton/__init__.py")
text = path.read_text()
old = """except ImportError as e:\n    _TRITON_AVAILABLE = False\n    _TRITON_ERROR = f\"ImportError: {e!s}\""""
new = """except Exception as e:\n    _TRITON_AVAILABLE = False\n    _TRITON_ERROR = f\"{type(e).__name__}: {e!s}\""""
if old not in text:
    raise SystemExit("comfy_kitchen triton import guard changed; update the patch")
path.write_text(text.replace(old, new, 1))
PY

WORKDIR /app
COPY server/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY server/yume_v2 /app/yume_v2
COPY spec /app/spec
COPY server/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENV YUME_SPEC_DIR=/app/spec \
    YUME_MODEL_DIR=/models \
    COMFY_URL=http://127.0.0.1:8188 \
    COMFY_HOME=/opt/ComfyUI \
    PYTHONUNBUFFERED=1 \
    PORT=8080
EXPOSE 8080
VOLUME ["/models"]
ENTRYPOINT ["/entrypoint.sh"]
