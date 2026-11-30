#!/bin/sh
set -eu
mkdir -p /models/checkpoints /models/loras
cat > /models/extra_model_paths.yaml <<'EOF'
yume:
  base_path: /models
  checkpoints: checkpoints
  loras: loras
EOF
if [ "${YUME_MOCK:-}" != "1" ]; then
  python "$COMFY_HOME/main.py" --listen 127.0.0.1 --port 8188 --disable-auto-launch --extra-model-paths-config /models/extra_model_paths.yaml &
fi
exec python -m uvicorn yume_v2.main:app --host :: --port "${PORT:-8080}"
