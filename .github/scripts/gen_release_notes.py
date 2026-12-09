#!/usr/bin/env python3
"""按提交记录生成 Release Notes（Markdown）。

优先级：仓库里的 RELEASE_NOTES_<tag>.md > 本脚本按提交记录生成 > GitHub 内置摘要。
本脚本实现第二种，输出格式与仓库既有的 RELEASE_NOTES_*.md 保持一致：

    ## v1.18.209 (2026-12-09)

    ### 新功能
    - llm: xxx

    ### 修复
    - quiz: xxx

    ---

    **完整变更历史:** [v1.17.206...v1.18.209](<repo>/compare/v1.17.206...v1.18.209)

用法::

    python .github/scripts/gen_release_notes.py --tag v1.18.209
    python .github/scripts/gen_release_notes.py --tag v1.18.209 --output notes.md
"""

from __future__ import annotations

import argparse
import contextlib
import subprocess
import sys
from collections import OrderedDict
from datetime import date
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

DEFAULT_REPO = "https://github.com/ju1c3rSH/uXueXiTongX"

#: 提交前缀 -> Release Notes 小节标题
SECTION_BY_PREFIX: OrderedDict[str, str] = OrderedDict(
    [
        ("feat", "新功能"),
        ("fix", "修复"),
        ("perf", "性能"),
        ("docs", "文档"),
        ("refactor", "重构"),
        ("test", "测试"),
        ("build", "构建与工程"),
        ("ci", "构建与工程"),
        ("chore", "构建与工程"),
        ("style", "构建与工程"),
        ("revert", "构建与工程"),
        # 中文前缀（历史提交里存在 "清理：" 这类写法）
        ("新增", "新功能"),
        ("功能", "新功能"),
        ("修复", "修复"),
        ("优化", "构建与工程"),
        ("清理", "构建与工程"),
        ("更新", "构建与工程"),
        ("文档", "文档"),
    ]
)

#: 未识别前缀归入的小节
DEFAULT_SECTION = "其他"

#: 小节在正文中的先后顺序
SECTION_ORDER = [
    "新功能",
    "修复",
    "性能",
    "重构",
    "测试",
    "构建与工程",
    "文档",
    DEFAULT_SECTION,
]


def _run(*args: str) -> str:
    try:
        proc = subprocess.run(  # noqa: S603
            ["git", *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout.strip()


def previous_tag(tag: str) -> str | None:
    """找到目标 tag 之前最近的一个 tag。"""
    found = _run("describe", "--tags", "--abbrev=0", f"{tag}^")
    return found or None


def commit_date(rev: str) -> str:
    raw = _run("log", "-1", "--format=%cs", rev)
    return raw or date.today().isoformat()


def commits_between(prev: str | None, tag: str) -> list[str]:
    """返回区间内的提交标题（不含 merge commit）。"""
    rev_range = f"{prev}..{tag}" if prev else tag
    raw = _run("log", "--no-merges", "--pretty=format:%s", rev_range)
    return [line.strip() for line in raw.splitlines() if line.strip()]


def classify(subject: str) -> tuple[str, str]:
    """把提交标题拆成 (小节标题, 正文)。

    识别 "feat(search): xxx" / "fix: xxx" / "清理：xxx" 等写法；
    scope 后缀与全角冒号都能正确剥离，无法识别的标题归入"其他"。
    """
    head = subject
    body = ""
    for separator in (":", "："):
        if separator in subject:
            head, _, body = subject.partition(separator)
            break
    prefix = head.strip().split("(")[0].split("/")[0].strip().lower()
    section = SECTION_BY_PREFIX.get(prefix, DEFAULT_SECTION)
    return section, body.strip() or subject.strip()


def render(tag: str, prev: str | None, subjects: list[str], repo: str) -> str:
    grouped: OrderedDict[str, list[str]] = OrderedDict()
    for subject in subjects:
        section, body = classify(subject)
        grouped.setdefault(section, []).append(body)

    lines: list[str] = [f"## {tag} ({commit_date(tag)})", ""]
    for section in SECTION_ORDER:
        items = grouped.get(section)
        if not items:
            continue
        lines.append(f"### {section}")
        lines.extend(f"- {item}" for item in items)
        lines.append("")

    lines.append("---")
    lines.append("")
    if prev:
        lines.append(f"**完整变更历史:** [{prev}...{tag}]({repo}/compare/{prev}...{tag})")
    else:
        lines.append("**完整变更历史:** 首次发布，无可比较的历史区间。")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="按提交记录生成 Release Notes")
    parser.add_argument("--tag", required=True, help="目标 tag，例如 v1.18.209")
    parser.add_argument("--previous", default=None, help="起始 tag，默认自动推断")
    parser.add_argument("--repo", default=DEFAULT_REPO, help="仓库 URL，用于生成比较链接")
    parser.add_argument("--output", default=None, help="输出文件，缺省写到标准输出")
    args = parser.parse_args(argv[1:])

    prev = args.previous or previous_tag(args.tag)
    subjects = commits_between(prev, args.tag)
    text = render(args.tag, prev, subjects, args.repo)

    if args.output:
        with Path(args.output).open("w", encoding="utf-8") as handle:
            handle.write(text)
        print(f"已生成 {args.output}（{len(subjects)} 条提交，起始 tag: {prev or '无'}）")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
