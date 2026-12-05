"""搜索配置 —— 通道模式、端点方言与检索参数"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any


class SearchMode(str, Enum):
    """搜索通道"""

    OFF = "off"
    ENGINE = "engine"
    AI_NATIVE = "ai_native"
    BOTH = "both"

    @classmethod
    def coerce(cls, value: Any) -> SearchMode:
        if isinstance(value, cls):
            return value
        text = str(value or "").strip().lower()
        aliases: dict[str, SearchMode] = {
            "off": cls.OFF,
            "none": cls.OFF,
            "disabled": cls.OFF,
            "false": cls.OFF,
            "engine": cls.ENGINE,
            "search_engine": cls.ENGINE,
            "ddg": cls.ENGINE,
            "ddgs": cls.ENGINE,
            "google": cls.ENGINE,
            "serp": cls.ENGINE,
            "web": cls.ENGINE,
            "ai_native": cls.AI_NATIVE,
            "ai": cls.AI_NATIVE,
            "native": cls.AI_NATIVE,
            "builtin": cls.AI_NATIVE,
            "both": cls.BOTH,
            "all": cls.BOTH,
        }
        resolved = aliases.get(text)
        if resolved is None:
            logging.warning("未知的搜索模式: %r，回退为 engine", value)
            return cls.ENGINE
        return resolved


class SearchDialect(str, Enum):
    """AI 内嵌搜索的端点方言"""

    AUTO = "auto"
    DEEPSEEK = "deepseek"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    KIMI = "kimi"
    BAILIAN = "bailian"
    NONE = "none"

    @classmethod
    def coerce(cls, value: Any) -> SearchDialect:
        if isinstance(value, cls):
            return value
        text = str(value or "").strip().lower()
        aliases: dict[str, SearchDialect] = {
            "auto": cls.AUTO,
            "": cls.AUTO,
            "deepseek": cls.DEEPSEEK,
            "openai": cls.OPENAI,
            "anthropic": cls.ANTHROPIC,
            "claude": cls.ANTHROPIC,
            "kimi": cls.KIMI,
            "moonshot": cls.KIMI,
            "bailian": cls.BAILIAN,
            "dashscope": cls.BAILIAN,
            "qwen": cls.BAILIAN,
            "none": cls.NONE,
            "unsupported": cls.NONE,
        }
        resolved = aliases.get(text)
        if resolved is None:
            logging.warning("未知的搜索方言: %r，回退为 auto", value)
            return cls.AUTO
        return resolved


@dataclass
class SearchConfig:
    """[search] 配置段的类型化视图"""

    mode: SearchMode = SearchMode.ENGINE
    dialect: SearchDialect = SearchDialect.AUTO
    max_uses: int = 5
    max_results: int = 8
    body_max_chars: int = 200
    context_max_chars: int = 2000
    max_items: int = 10
    dedup_threshold: float = 0.8

    def __post_init__(self) -> None:
        self.mode = SearchMode.coerce(self.mode)
        self.dialect = SearchDialect.coerce(self.dialect)
        self.max_uses = _clamp(self.max_uses, 1, 20, 5, "max_uses")
        self.max_results = _clamp(self.max_results, 1, 50, 8, "max_results")
        self.body_max_chars = _clamp(self.body_max_chars, 50, 2000, 200, "body_max_chars")
        self.context_max_chars = _clamp(
            self.context_max_chars, 200, 20000, 2000, "context_max_chars"
        )
        self.max_items = _clamp(self.max_items, 1, 50, 10, "max_items")
        try:
            self.dedup_threshold = float(self.dedup_threshold)
        except (TypeError, ValueError):
            logging.warning("dedup_threshold=%r 非法，使用默认值 0.8", self.dedup_threshold)
            self.dedup_threshold = 0.8
        if not 0.0 < self.dedup_threshold <= 1.0:
            logging.warning("dedup_threshold=%s 超出 (0,1]，使用默认值 0.8", self.dedup_threshold)
            self.dedup_threshold = 0.8

    @property
    def engine_enabled(self) -> bool:
        return self.mode in (SearchMode.ENGINE, SearchMode.BOTH)

    @property
    def native_enabled(self) -> bool:
        return self.mode in (SearchMode.AI_NATIVE, SearchMode.BOTH)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> SearchConfig:
        d = d or {}
        return cls(
            mode=d.get("mode", SearchMode.ENGINE),
            dialect=d.get("dialect", SearchDialect.AUTO),
            max_uses=d.get("max_uses", 5),
            max_results=d.get("max_results", 8),
            body_max_chars=d.get("body_max_chars", 200),
            context_max_chars=d.get("context_max_chars", 2000),
            max_items=d.get("max_items", 10),
            dedup_threshold=d.get("dedup_threshold", 0.8),
        )


def _clamp(value: Any, low: int, high: int, default: int, name: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        logging.warning("%s=%r 非法，使用默认值 %d", name, value, default)
        return default
    if number < low or number > high:
        logging.warning("%s=%d 超出 [%d,%d]，使用默认值 %d", name, number, low, high, default)
        return default
    return number
