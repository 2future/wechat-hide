#!/bin/bash
cd "$(dirname "$0")" || exit 1

clear 2>/dev/null || true
echo "======================================"
echo "  WeChat Hide 启动中…"
echo "======================================"
echo

# Stop leftover server from earlier browser mode
if command -v lsof >/dev/null 2>&1; then
  for p in $(seq 8765 8795); do
    lsof -tiTCP:"$p" -sTCP:LISTEN 2>/dev/null | xargs kill -9 2>/dev/null || true
  done
fi

if [ -x ".venv/bin/python" ]; then
  PYTHON=".venv/bin/python"
else
  PYTHON="python3"
fi

echo "Python: $PYTHON"
"$PYTHON" -c "import cv2, numpy, PIL, webview" 2>/dev/null || {
  echo "正在安装依赖…"
  "$PYTHON" -m pip install -r requirements.txt
}

echo
echo "即将打开独立窗口。关闭窗口即退出。"
echo "若弹出摄像头权限，请允许。"
echo

export PYTHONUNBUFFERED=1
"$PYTHON" -m wechat_hide gui
CODE=$?

echo
if [ "$CODE" -ne 0 ]; then
  echo "启动失败，退出码: $CODE"
  echo "可查看日志: data/app.log"
  tail -30 data/app.log 2>/dev/null || true
fi
echo "按回车关闭终端…"
read -r _
exit "$CODE"
