#!/usr/bin/env python3
"""计算项目版本号（CI 侧入口）。

真正的实现复用 src/version.py 里的 compute_version()——也就是 App 运行时
显示版本号用的那个函数。这样 CI 打包出的版本号与用户在界面上看到的版本号
必然一致，不会出现两处实现各自漂移的情况。

用法::

    python .github/scripts/compute_version.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PROJECT_ROOT / "src"))

from version import compute_version  # noqa: E402


def main() -> int:
    print(compute_version())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
