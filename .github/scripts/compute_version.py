#!/usr/bin/env python3
"""计算项目版本号（CI 侧入口）。

真正的实现复用 src/version.py 里的 compute_version()——也就是 App 运行时
显示版本号用的那个函数。这样 CI 打包出的版本号与用户在界面上看到的版本号
必然一致，不会出现两处实现各自漂移的情况。

用法::

    python .github/scripts/compute_version.py
"""

from __future__ import annotations

import contextlib
import sys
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

from version import compute_version  # noqa: E402


def main() -> int:
    print(compute_version())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
