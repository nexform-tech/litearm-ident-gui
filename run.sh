#!/usr/bin/env bash
# Launch the LiteArm identification GUI on Linux/WSL.
# All paths are resolved relative to this script; no hard-coded absolute paths.
set -euo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
cd "$APP_DIR"

# shellcheck source=qt_env.sh
. "$APP_DIR/qt_env.sh"

candidates=(
  "${PYTHON:-}"
  "$APP_DIR/.venv/bin/python"
  "python3"
  "python"
)

for candidate in "${candidates[@]}"; do
  [ -z "$candidate" ] && continue
  if command -v "$candidate" >/dev/null 2>&1; then
    exec "$candidate" "$APP_DIR/main.py" "$@"
  fi
done

echo "未找到 Python 解释器。请在本目录创建 .venv 并安装 requirements.txt，或设置 PYTHON=..." >&2
exit 1
