#!/bin/bash
cd "$(dirname "$0")" || exit 1

clear 2>/dev/null || true
echo "======================================"
echo "  WeChat Hide"
echo "  首次运行会自动安装依赖，请稍候"
echo "======================================"
echo

# Stop leftover local servers
if command -v lsof >/dev/null 2>&1; then
  for p in $(seq 8765 8795); do
    lsof -tiTCP:"$p" -sTCP:LISTEN 2>/dev/null | xargs kill -9 2>/dev/null || true
  done
fi

chmod +x ./bootstrap.sh 2>/dev/null || true

echo "即将打开独立窗口。关闭窗口即退出。"
echo "若弹出摄像头/辅助功能权限，请允许。"
echo

./bootstrap.sh run
CODE=$?

echo
if [ "$CODE" -ne 0 ]; then
  echo "启动失败，退出码: $CODE"
  echo "可查看日志:"
  echo "  data/bootstrap.log"
  echo "  data/app.log"
  echo
  tail -40 data/bootstrap.log 2>/dev/null || true
fi
echo "按回车关闭终端…"
read -r _
exit "$CODE"
