#!/usr/bin/env python3
"""CI 冒烟测试：逐个导入关键模块，把失败原因打全。

GitHub Actions 的日志里只有退出码、没有 traceback 时极难定位，
所以这里逐个模块单独 import，并把异常完整打印出来。

还会单独探测重量级原生依赖（PyQt5 / onnxruntime / ddddocr / selenium），
用来区分「代码有错」和「runner 环境缺原生库」。

用法::

    python .github/scripts/smoke_test.py
"""

from __future__ import annotations

import contextlib
import importlib
import platform
import sys
import traceback
from pathlib import Path


def _force_utf8_output() -> None:
    """把 stdout/stderr 强制切到 UTF-8。

    Windows runner 上 Python 默认用 cp1252 输出，一旦打印中文（含异常 traceback）
    就会抛 UnicodeEncodeError，甚至因为写 stderr 失败而丢掉整个报错信息。
    """
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")


_force_utf8_output()

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PROJECT_ROOT / "src"))

#: 项目模块：任一导入失败都视为代码问题，CI 直接失败
PROJECT_MODULES = [
    "app.config",
    "app._config_manager",
    "app._driver_manager",
    "app.auto_answer",
    "app.auto_answer._llm",
    "app.auto_answer._search_cleaner",
    "app.utils.config",
]

#: 重量级原生依赖：仅探测，装不上通常是 runner 环境问题
NATIVE_MODULES = [
    "PyQt5.QtCore",
    "PyQt5.QtWidgets",
    "selenium",
    "onnxruntime",
    "ddddocr",
]


def _try_import(name: str) -> tuple[bool, str]:
    """导入模块，返回 (是否成功, 失败时的完整 traceback)。"""
    try:
        importlib.import_module(name)
    except BaseException:  # 需要捕获一切异常以便打印完整 traceback
        return False, traceback.format_exc()
    return True, ""


def main() -> int:
    print(f"python  : {sys.version}")
    print(f"platform: {platform.platform()}")
    print(f"root    : {_PROJECT_ROOT}")
    print()

    print("=== 原生依赖探测 ===")
    native_failed: list[str] = []
    for name in NATIVE_MODULES:
        ok, tb = _try_import(name)
        print(f"[{'ok  ' if ok else 'FAIL'}] {name}")
        if not ok:
            native_failed.append(name)
            print(tb.rstrip())
    print()

    print("=== 项目模块导入 ===")
    failed: list[str] = []
    for name in PROJECT_MODULES:
        ok, tb = _try_import(name)
        print(f"[{'ok  ' if ok else 'FAIL'}] {name}")
        if not ok:
            failed.append(name)
            print(tb.rstrip())
    print()

    if failed:
        print(f"冒烟测试失败：{len(failed)} 个模块导入异常 -> {', '.join(failed)}")
        return 1
    print(f"冒烟测试通过：{len(PROJECT_MODULES)} 个模块全部导入成功")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
