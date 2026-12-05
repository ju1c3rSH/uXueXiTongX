"""AI 内嵌搜索的工具声明 —— 方言到线格式的唯一映射"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from urllib.parse import urlsplit

from ...config import APIProtocol, SearchConfig, SearchDialect


__all__ = [
    "SearchToolSpec",
    "build_search_tool_spec",
    "is_tool_rejection",
    "resolve_dialect",
    "supports_protocol",
]


@dataclass(frozen=True)
class SearchToolSpec:
    """一份工具声明及其连带约束"""

    tools: list[dict] | None = None
    extra_body: dict | None = None
    drops_response_format: bool = False
    drops_text_format: bool = False
    requires_thinking_off: bool = False
    requires_tool_roundtrip: bool = False
    display_name: str = ""


_HOST_DIALECTS: dict[str, SearchDialect] = {
    "api.deepseek.com": SearchDialect.DEEPSEEK,
    "api.openai.com": SearchDialect.OPENAI,
    "api.anthropic.com": SearchDialect.ANTHROPIC,
    "api.moonshot.cn": SearchDialect.KIMI,
    "api.moonshot.ai": SearchDialect.KIMI,
    "dashscope.aliyuncs.com": SearchDialect.BAILIAN,
}

_MODEL_DIALECTS: tuple[tuple[str, SearchDialect], ...] = (
    ("deepseek", SearchDialect.DEEPSEEK),
    ("kimi", SearchDialect.KIMI),
    ("moonshot", SearchDialect.KIMI),
    ("qwen", SearchDialect.BAILIAN),
    ("claude", SearchDialect.ANTHROPIC),
    ("gpt", SearchDialect.OPENAI),
)

_PROTOCOL_SUPPORT: dict[SearchDialect, frozenset[APIProtocol]] = {
    SearchDialect.DEEPSEEK: frozenset({
        APIProtocol.OPENAI_CHAT,
        APIProtocol.OPENAI_RESPONSES,
        APIProtocol.ANTHROPIC,
    }),
    SearchDialect.OPENAI: frozenset({APIProtocol.OPENAI_RESPONSES}),
    SearchDialect.ANTHROPIC: frozenset({APIProtocol.ANTHROPIC}),
    SearchDialect.KIMI: frozenset({APIProtocol.OPENAI_CHAT}),
    SearchDialect.BAILIAN: frozenset({
        APIProtocol.OPENAI_CHAT,
        APIProtocol.OPENAI_RESPONSES,
        APIProtocol.ANTHROPIC,
    }),
    SearchDialect.AUTO: frozenset(),
    SearchDialect.NONE: frozenset(),
}

_HTTP_BAD_REQUEST: int = 400

_TOOL_REJECTION_HINTS: tuple[str, ...] = (
    "tool",
    "unsupported",
    "unknown",
    "not support",
)


def _host_of(base_url: str) -> str:
    text = (base_url or "").strip().lower()
    if not text:
        return ""
    if "://" not in text:
        text = "//" + text
    try:
        netloc = urlsplit(text).netloc
    except ValueError:
        return ""
    return netloc.split(":")[0]


def resolve_dialect(search_cfg: SearchConfig, base_url: str, model: str) -> SearchDialect:
    """手工覆盖优先，其次按 host 匹配，最后按模型名兜底"""

    if search_cfg.dialect is not SearchDialect.AUTO:
        return search_cfg.dialect

    host = _host_of(base_url)
    if host in _HOST_DIALECTS:
        return _HOST_DIALECTS[host]

    lowered = (model or "").strip().lower()
    for token, dialect in _MODEL_DIALECTS:
        if token in lowered:
            return dialect
    if lowered.startswith(("o1", "o3", "o4")):
        return SearchDialect.OPENAI
    return SearchDialect.NONE


def supports_protocol(dialect: SearchDialect, protocol: APIProtocol) -> bool:
    return protocol in _PROTOCOL_SUPPORT.get(dialect, frozenset())


def build_search_tool_spec(
    dialect: SearchDialect,
    protocol: APIProtocol,
    max_uses: int,
) -> SearchToolSpec | None:
    """方言与协议组合的可用工具声明；不兼容时返回 None"""

    if not supports_protocol(dialect, protocol):
        return None

    if dialect is SearchDialect.DEEPSEEK:
        tool = {"type": "deepseek_web_search"}
        if protocol is not APIProtocol.OPENAI_RESPONSES:
            tool["name"] = "deepseek_web_search"
        spec = SearchToolSpec(
            tools=[tool],
            drops_response_format=protocol is APIProtocol.OPENAI_CHAT,
            drops_text_format=protocol is APIProtocol.OPENAI_RESPONSES,
            display_name="DeepSeek",
        )
    elif dialect is SearchDialect.OPENAI:
        spec = SearchToolSpec(tools=[{"type": "web_search"}], display_name="OpenAI")
    elif dialect is SearchDialect.ANTHROPIC:
        spec = SearchToolSpec(
            tools=[{
                "type": "web_search_20250305",
                "name": "web_search",
                "max_uses": max_uses,
            }],
            display_name="Anthropic",
        )
    elif dialect is SearchDialect.KIMI:
        spec = SearchToolSpec(
            tools=[{"type": "builtin_function", "function": {"name": "$web_search"}}],
            requires_thinking_off=True,
            requires_tool_roundtrip=True,
            display_name="Kimi",
        )
    elif dialect is SearchDialect.BAILIAN:
        if protocol is APIProtocol.OPENAI_CHAT:
            spec = SearchToolSpec(
                extra_body={"enable_search": True},
                display_name="Bailian",
            )
        else:
            spec = SearchToolSpec(tools=[{"type": "web_search"}], display_name="Bailian")
    else:
        return None

    return spec


def is_tool_rejection(error: Exception) -> bool:
    """识别服务端因不认识工具声明而给出的 400"""

    status = getattr(error, "status_code", None)
    message = str(error).lower()
    if status is None:
        if str(_HTTP_BAD_REQUEST) not in message:
            return False
    elif status != _HTTP_BAD_REQUEST:
        return False
    return any(hint in message for hint in _TOOL_REJECTION_HINTS)


logging.getLogger(__name__).addHandler(logging.NullHandler())
