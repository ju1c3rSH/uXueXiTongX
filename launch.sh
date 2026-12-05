#!/usr/bin/env bash
# Linux 启动脚本（对应 Windows 侧的 launch.ps1）
# 用法: ./launch.sh
set -euo pipefail
cd "$(dirname "$0")"

VENV=".venv"
if [ ! -x "$VENV/bin/python" ]; then
    echo "未找到虚拟环境 $VENV" >&2
    echo "请先创建并安装依赖:" >&2
    echo "  python3 -m venv $VENV" >&2
    echo "  $VENV/bin/pip install -r requirements.txt" >&2
    exit 1
fi

# 无显示环境时提示（GUI 需要 X11，可用 xvfb-run ./launch.sh）
if [ -z "${DISPLAY:-}" ]; then
    echo "提示: 未检测到 DISPLAY，GUI 可能无法显示。可用 xvfb-run ./launch.sh 启动" >&2
fi

# Selenium Manager 在受限网络下会卡在驱动版本校验；驱动已缓存时直接离线使用
export SE_OFFLINE="${SE_OFFLINE:-true}"

exec "$VENV/bin/python" src/main.py
