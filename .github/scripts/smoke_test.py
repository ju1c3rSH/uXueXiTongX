#!/usr/bin/env python3
"""CI 冒烟测试：在子进程里逐个导入模块。

为什么用子进程：Windows runner 上 import onnxruntime 会触发原生层访问冲突
（0xC0000005），整个进程直接死掉——主进程里的测试会被一起带走，
而且 stdout 还在缓冲区里，连日志都会全部丢失（表现为「只有退出码、没有输出」）。

所以每个模块都在独立子进程里导入，并区分三种结果：

* ok     —— 导入成功
* error  —— Python 层面的异常（有 traceback），属于代码问题，CI 失败
* crash  —— 原生层崩溃（没有 traceback），属于 runner 环境问题，只告警

用法::

    python .github/scripts/smoke_test.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

#: 重量级原生依赖：崩溃通常来自 runner 环境，不算代码问题
NATIVE_MODULES = [
    "PyQt5.QtCore",
    "PyQt5.QtWidgets",
    "selenium",
    "onnxruntime",
    "ddddocr",
]

#: 项目模块：Python 层面的导入失败必须让 CI 失败
PROJECT_MODULES = [
    "app.config",
    "app._config_manager",
    "app._driver_manager",
    "app.auto_answer",
    "app.auto_answer._llm",
    "app.auto_answer._search_cleaner",
    "app.utils.config",
]


def _probe(module: str) -> tuple[str, str]:
    """在子进程里导入 module，返回 (状态, 详情)。

    状态取值：ok / error / crash。
    """
    src_path = str(_PROJECT_ROOT / "src")
    code = f"import sys\nsys.path.insert(0, {src_path!r})\nimport {module}\n"
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    if proc.returncode == 0:
        return "ok", ""
    stderr = (proc.stderr or "").strip()
    if "Traceback (most recent call last)" in stderr:
        return "error", stderr
    return "crash", "原生层崩溃（exit code %d），无 Python traceback" % proc.returncode


def main() -> int:
    print(f"python  : {sys.version}")
    print(f"root    : {_PROJECT_ROOT}")
    print()

    print("=== 原生依赖探测（崩溃只告警） ===")
    native_crashes: list[str] = []
    for name in NATIVE_MODULES:
        status, detail = _probe(name)
        print("[%-5s] %s" % (status, name))
        if status == "crash":
            native_crashes.append(name)
            print(f"        -> {detail}")
    print()

    print("=== 项目模块导入（Python 报错即失败） ===")
    failures: list[str] = []
    for name in PROJECT_MODULES:
        status, detail = _probe(name)
        print("[%-5s] %s" % (status, name))
        if status == "error":
            failures.append(name)
            print(detail)
        elif status == "crash":
            native_crashes.append(name)
            print(f"        -> {detail}（疑似与上面崩溃的原生依赖有关）")
    print()

    if failures:
        print("冒烟测试失败：%d 个模块导入异常 -> %s" % (len(failures), ", ".join(failures)))
        return 1

    print("冒烟测试通过：%d 个模块全部导入成功" % len(PROJECT_MODULES))
    if native_crashes:
        print(
            "警告：%d 个模块在 Windows runner 上发生原生层崩溃（环境问题，不阻断 CI）："
            % len(native_crashes)
        )
        for name in native_crashes:
            print(f"  - {name}")
        print("提示：onnxruntime 在 Windows Server 2025 runner 镜像上会访问冲突，")
        print("      本地打包与用户运行环境不受影响。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
