"""配置提供者 — 从 global_config 读取并构建类型化配置对象

所有 dataclass 不直接依赖 global_config，通过 from_dict(dict) 注入。
ConfigProvider 负责桥接 global_config 与类型安全配置。
配置为热更新：每次调用都从 global_config 最新值重新构建。
"""

from app.utils import global_config

from ._ai_config import (
    ANTHROPIC_MIN_BUDGET,
    AIConfig,
    APIProtocol,
    ThinkingEffort,
    ThinkingMode,
)
from ._behavior_config import BehaviorConfig
from ._quiz_config import QuizConfig
from ._search_config import SearchConfig, SearchDialect, SearchMode

__all__ = [
    "ConfigProvider",
    "QuizConfig",
    "AIConfig",
    "BehaviorConfig",
    "SearchConfig",
    "APIProtocol",
    "ThinkingEffort",
    "ThinkingMode",
    "SearchMode",
    "SearchDialect",
    "ANTHROPIC_MIN_BUDGET",
]


class ConfigProvider:

    @staticmethod
    def get_quiz() -> QuizConfig:
        return QuizConfig.from_dict(global_config.get("quiz", {}))

    @staticmethod
    def get_ai() -> AIConfig:
        return AIConfig.from_dict(global_config.get("openai", {}))

    @staticmethod
    def get_behavior() -> BehaviorConfig:
        return BehaviorConfig.from_dict(global_config.get("auto_course", {}))

    @staticmethod
    def get_search() -> SearchConfig:
        raw = dict(global_config.get("search", {}) or {})
        legacy = global_config.get("auto_course", {}) or {}
        if "mode" not in raw:
            raw["mode"] = "engine" if legacy.get("enable_search", True) else "off"
        legacy_keys = {
            "max_results": "search_max_results",
            "body_max_chars": "search_body_max_chars",
            "context_max_chars": "search_context_max_chars",
            "max_items": "search_max_items",
            "dedup_threshold": "search_dedup_threshold",
        }
        for key, legacy_key in legacy_keys.items():
            if key not in raw and legacy_key in legacy:
                raw[key] = legacy[legacy_key]
        return SearchConfig.from_dict(raw)
