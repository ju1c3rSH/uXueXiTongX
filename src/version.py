"""Auto-generated version from git history. Falls back to "0.0.0" when .git unavailable."""

import subprocess
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def compute_version() -> str:
    git_dir = _PROJECT_ROOT / ".git"
    if git_dir.is_dir():
        try:
            total = int(subprocess.check_output(
                ["git", "rev-list", "--count", "HEAD"],
                cwd=_PROJECT_ROOT, text=True
            ).strip())
            feats = int(subprocess.check_output(
                ["git", "rev-list", "--count", "--grep=^feat", "HEAD"],
                cwd=_PROJECT_ROOT, text=True
            ).strip())
            return f"1.{feats}.{total}"
        except Exception:
            pass
    # 为打包exe提供一个版本来源，优先从资源文件读取（build.ps1 会写入版本），其次尝试从安装包元数据读取，最后退回默认版本
    try:
        import sys
        root = Path(getattr(sys, '_MEIPASS', str(Path.cwd()))).absolute()
        vf = root / "src" / "resources" / "version.txt"
        if vf.is_file():
            return vf.read_text(encoding="utf-8-sig").strip()
    except Exception:
        pass
    try:
        from importlib.metadata import version as _pv
        return _pv("uXueXiTongX")
    except Exception:
        pass
    return "0.0.0"


__version__ = compute_version()
