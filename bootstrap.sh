#!/bin/bash
# Auto-create venv + install deps, then optionally launch the app.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

mkdir -p "$ROOT/data"
LOG="$ROOT/data/bootstrap.log"

log() {
  echo "$@"
  echo "$(date '+%F %T')  $*" >>"$LOG"
}

pick_python() {
  if command -v python3 >/dev/null 2>&1; then
    command -v python3
    return
  fi
  if [ -x /usr/bin/python3 ]; then
    echo /usr/bin/python3
    return
  fi
  return 1
}

ensure_venv() {
  if [ -x "$ROOT/.venv/bin/python" ]; then
    return 0
  fi
  log "未找到虚拟环境，正在创建 .venv …"
  local syspy
  syspy="$(pick_python)" || {
    log "错误：本机没有 python3。请先安装 Python 3（python.org 或 xcode-select --install）。"
    return 1
  }
  "$syspy" -m venv "$ROOT/.venv"
  log "虚拟环境已创建。"
}

deps_ok() {
  "$ROOT/.venv/bin/python" -c "import cv2, numpy, PIL, webview" >/dev/null 2>&1
}

ensure_deps() {
  local stamp="$ROOT/.venv/.deps_ok"
  local need=0
  if ! deps_ok; then
    need=1
  elif [ ! -f "$stamp" ]; then
    need=1
  elif [ "$ROOT/requirements.txt" -nt "$stamp" ]; then
    need=1
  fi

  if [ "$need" -eq 0 ]; then
    return 0
  fi

  log "正在自动安装依赖（首次或依赖有更新时需要一点时间）…"
  "$ROOT/.venv/bin/python" -m pip install --upgrade pip setuptools wheel >>"$LOG" 2>&1 || true
  if ! "$ROOT/.venv/bin/python" -m pip install -r "$ROOT/requirements.txt" >>"$LOG" 2>&1; then
    log "依赖安装失败，请查看 data/bootstrap.log"
    return 1
  fi
  if ! deps_ok; then
    log "依赖安装后仍无法导入，请查看 data/bootstrap.log"
    return 1
  fi
  touch "$stamp"
  log "依赖安装完成。"
}

ensure_models() {
  log "检查人脸模型…"
  "$ROOT/.venv/bin/python" -m wechat_hide download-models >>"$LOG" 2>&1 || true
}

run_app() {
  export PYTHONUNBUFFERED=1
  exec "$ROOT/.venv/bin/python" -m wechat_hide gui
}

main() {
  log "==== bootstrap start ($*) ===="
  ensure_venv
  ensure_deps
  ensure_models

  case "${1:-run}" in
    setup)
      log "环境已就绪。"
      ;;
    run|*)
      log "启动 WeChat Hide…"
      run_app
      ;;
  esac
}

main "$@"
