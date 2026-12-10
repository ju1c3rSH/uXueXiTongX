#!/usr/bin/env python3
"""用系统 CRT 覆盖 PyQt5 自带的旧 CRT DLL。

PyQt5-Qt5 5.15.2 自带 2021 年的 msvcp140 / vcruntime140 系列 DLL。若先加载
PyQt5 再加载 onnxruntime.dll，onnxruntime 会因 CRT 版本混用直接访问冲突
(0xC0000005) 崩溃——在 GitHub Actions 的 Windows runner 上必现，
构建期 PyInstaller 的隔离子进程 import ddddocr 时就会被打死。

build.spec 已经在打包产物里把系统 CRT 拷进 PyQt5\\Qt5\\bin，但构建过程本身
会先崩，所以构建前需要先覆盖一次。本脚本幂等，重复执行安全。

用法::

    python .github/scripts/fix_pyqt_crt.py
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

#: 需要覆盖的 CRT 系列 DLL
CRT_DLLS = (
    "concrt140.dll",
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll",
)


def _pyqt5_bin() -> Path | None:
    """定位 PyQt5/Qt5/bin 目录。"""
    try:
        import PyQt5  # noqa: PLC0415 - 放在函数内，避免未装 PyQt5 时导入即失败
    except ImportError:
        return None
    return Path(PyQt5.__file__).resolve().parent / "Qt5" / "bin"


def main() -> int:
    bin_dir = _pyqt5_bin()
    if bin_dir is None or not bin_dir.is_dir():
        print(f"未找到 PyQt5/Qt5/bin ({bin_dir})，跳过 CRT 修复")
        return 0

    # CRT 必须来自 Windows 系统目录；Python 的 DLLs 目录里没有这些文件
    system_root = Path(os.environ.get("SystemRoot", "C:/Windows"))  # noqa: SIM112 - Windows 环境变量就是这个名字
    system32 = system_root / "System32"

    replaced: list[str] = []
    for name in CRT_DLLS:
        bundled = bin_dir / name
        source = system32 / name
        if not bundled.is_file() or not source.is_file():
            continue
        try:
            shutil.copy2(source, bundled)
        except OSError as exc:
            print(f"  跳过 {name}: {exc}")
            continue
        replaced.append(name)

    if replaced:
        print("已用系统 CRT 覆盖 PyQt5 自带的 DLL: " + ", ".join(replaced))
    else:
        print("无需替换（系统缺少对应 CRT，或 PyQt5 未自带）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
