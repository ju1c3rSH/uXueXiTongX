"""依赖自检与安装工具。

供 launch.sh / launch.ps1 在启动主程序前调用：

1. 解析 requirements.txt，逐项检查当前虚拟环境中是否已安装对应版本；
2. 缺失的依赖通过国内镜像源安装（默认清华源，可用 PYPI_MIRROR_URL 覆盖）；
3. 全部齐备时以退出码 0 结束，不做任何网络请求。

设计要点：
- 只做「检查 / 安装」两件事，不升级已满足的依赖，避免启动被拖慢；
- 依赖 packaging 做版本比对，但 packaging 本身可能尚未安装，
  因此优先回退到 pip 内置的 pip._vendor.packaging；
- 始终通过 -i 指定镜像源并附加 --trusted-host，避免回落到 PyPI 官方源。
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as installed_version
from pathlib import Path

#: 默认使用的国内 PyPI 镜像（清华源）
DEFAULT_MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"

#: 镜像源可信主机（镜像均为 https，按需扩展）
TRUSTED_HOSTS = ("pypi.tuna.tsinghua.edu.cn", "mirrors.aliyun.com")

#: 启动主程序并不需要的开发期依赖，默认不检查
OPTIONAL_PACKAGES = frozenset({
    "pytest", "altgraph", "pefile", "pyinstaller", "pyinstaller-hooks-contrib",
})

_REQUIREMENT_RE = re.compile(r"^\s*([A-Za-z0-9._-]+)\s*(\[.*?\])?\s*([<>=!~].*)?$")


#: packaging 用于版本比对；未安装时回退到 pip 内置副本，两者都无则降级为「只看包在不在」
try:
    from packaging.requirements import Requirement  # type: ignore[import-not-found]
    from packaging.utils import canonicalize_name  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - 取决于运行环境
    try:
        from pip._vendor.packaging.requirements import (  # type: ignore[import-not-found]
            Requirement,
        )
        from pip._vendor.packaging.utils import (  # type: ignore[import-not-found]
            canonicalize_name,
        )
    except ImportError:  # pragma: no cover - 取决于运行环境
        Requirement = None  # type: ignore[assignment]
        canonicalize_name = None  # type: ignore[assignment]



def parse_requirements(path: Path) -> list[str]:
    """读取 requirements.txt，返回非注释、非空、非 pip 选项行。"""
    if not path.is_file():
        return []
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            lines.append(line)
    return lines


def requirement_name(spec: str) -> str:
    """提取需求行的包名（去掉版本约束与 extras）。"""
    match = _REQUIREMENT_RE.match(spec)
    return match.group(1) if match else spec.strip()


def _is_satisfied(spec: str) -> bool:
    """判断当前环境中已安装的版本是否满足该需求行。"""
    name = requirement_name(spec)
    canonical = canonicalize_name(name) if canonicalize_name else name.lower()
    try:
        current = installed_version(canonical)
    except PackageNotFoundError:
        return False

    if Requirement is None:
        # 没有 packaging 时退化为「只看包在不在」
        return True

    try:
        req = Requirement(spec)
    except Exception:  # 需求行格式异常不应阻断启动
        return True
    if not req.specifier:
        return True
    return req.specifier.contains(current, prereleases=True)


def find_missing(specs: list[str], skip_optional: bool = True) -> list[str]:
    """返回尚未满足的需求行。"""
    missing: list[str] = []
    for spec in specs:
        name = requirement_name(spec)
        if skip_optional and name.lower() in OPTIONAL_PACKAGES:
            continue
        if not _is_satisfied(spec):
            missing.append(spec)
    return missing


def resolve_mirror() -> str:
    """返回当前使用的镜像源地址（PYPI_MIRROR_URL 优先）。"""
    return os.environ.get("PYPI_MIRROR_URL") or DEFAULT_MIRROR


def install_missing(missing: list[str], mirror: str, python: str | None = None) -> bool:
    """从镜像源安装缺失依赖，返回是否成功。"""
    if not missing:
        return True

    exe = python or sys.executable
    cmd = [
        exe,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        "-i",
        mirror,
    ]
    for host in TRUSTED_HOSTS:
        cmd += ["--trusted-host", host]
    cmd += missing

    print(f"[deps] 缺失 {len(missing)} 个依赖，正在从镜像源安装: {mirror}")
    for spec in missing:
        print(f"        - {spec}")

    try:
        result = subprocess.run(cmd, check=False)  # noqa: S603
    except OSError as exc:
        print(f"[deps] 安装失败: {exc}", file=sys.stderr)
        return False

    if result.returncode != 0:
        print(f"[deps] 安装失败（pip 退出码 {result.returncode}）", file=sys.stderr)
        return False
    return True


def main() -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="检查并安装 requirements.txt 中的依赖")
    parser.add_argument(
        "-r",
        "--requirements",
        default="requirements.txt",
        help="依赖清单路径（默认 requirements.txt）",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="只检查不安装，缺失时以退出码 1 结束",
    )
    parser.add_argument(
        "--include-optional",
        action="store_true",
        help="一并检查 pytest/pyinstaller 等开发期依赖",
    )
    args = parser.parse_args()

    req_path = Path(args.requirements).resolve()
    specs = parse_requirements(req_path)
    if not specs:
        print(f"[deps] 未找到依赖清单或清单为空: {req_path}", file=sys.stderr)
        return 0

    missing = find_missing(specs, skip_optional=not args.include_optional)
    if not missing:
        print(f"[deps] 依赖齐备（{len(specs)} 项）")
        return 0

    if args.check_only:
        print(f"[deps] 缺失 {len(missing)} 个依赖:")
        for spec in missing:
            print(f"        - {spec}")
        return 1

    mirror = resolve_mirror()
    if not install_missing(missing, mirror):
        return 1

    # 安装后复查，仍缺失则判定失败
    still = find_missing(specs, skip_optional=not args.include_optional)
    if still:
        print("[deps] 安装后仍有依赖缺失:", file=sys.stderr)
        for spec in still:
            print(f"        - {spec}", file=sys.stderr)
        return 1

    print("[deps] 依赖安装完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
