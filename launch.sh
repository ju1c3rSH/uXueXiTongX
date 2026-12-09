#!/usr/bin/env bash
# Linux 启动脚本（对应 Windows 侧的 launch.ps1）
# 用法: ./launch.sh
#
# 启动流程：准备虚拟环境 -> 用国内镜像源检查并补齐依赖 -> 启动主程序。
# 镜像源可通过环境变量 PYPI_MIRROR_URL 覆盖，默认清华源。
set -euo pipefail
cd "$(dirname "$0")"

VENV=".venv"
PY="$VENV/bin/python"

# 1) 准备虚拟环境
if [ ! -x "$PY" ]; then
    echo "[launch] 未找到虚拟环境 $VENV，正在创建..."
    if ! command -v python3 >/dev/null 2>&1; then
        echo "错误: 未找到 python3，请先安装 Python 3.11+" >&2
        exit 1
    fi
    python3 -m venv "$VENV"
    PY="$VENV/bin/python"
fi

# 2) 依赖自检：缺失的包从国内镜像源安装（详见 src/tools/check_deps.py）
"$PY" src/tools/check_deps.py -r requirements.txt

# 3) 无显示环境时提示（GUI 需要 X11，可用 xvfb-run ./launch.sh）
if [ -z "${DISPLAY:-}" ]; then
    echo "提示: 未检测到 DISPLAY，GUI 可能无法显示。可用 xvfb-run ./launch.sh 启动" >&2
fi

# Selenium Manager 在受限网络下会卡在驱动版本校验；驱动已缓存时直接离线使用
export SE_OFFLINE="${SE_OFFLINE:-true}"

exec "$PY" src/main.py
