"""LLM Provider 适配层

把「模型接口协议」的差异全部收敛在这里：

============  ==========================  ==================================
协议          Provider                     实现要点
============  ==========================  ==================================
openai_chat   :class:`OpenAIChatProvider`   ``/v1/chat/completions``
openai_responses :class:`OpenAIResponsesProvider` ``/v1/responses``
anthropic     :class:`AnthropicProvider`   ``/v1/messages``
============  ==========================  ==================================

新增一种协议 = 写一个 Provider + 在 :data:`_PROVIDERS` 注册，
配置层、GUI 层、答题管线都不需要改动。
"""

from ...config import (
    AIConfig,
    APIProtocol,
    SearchConfig,
    SearchDialect,
    SearchMode,
    ThinkingEffort,
    ThinkingMode,
)
from ._anthropic import ANTHROPIC_VERSION, AnthropicAPIError, AnthropicProvider
from ._base import (
    STREAM_CONTENT,
    STREAM_REASONING,
    ChunkCallback,
    ContentPart,
    ImagePart,
    LLMError,
    LLMProvider,
    LLMRequestError,
    LLMResponseError,
    LLMResult,
    Message,
    TextPart,
    parse_json_payload,
    text_of,
)
from ._effort import (
    ThinkingPlan,
    resolve_thinking_plan,
    to_anthropic_effort,
    to_openai_effort,
)
from ._openai import (
    OpenAIChatProvider,
    OpenAIResponsesProvider,
    build_openai_client,
)
from ._search_tool import SearchToolSpec
from ._stream_logger import (
    DEFAULT_FLUSH_INTERVAL,
    STREAM_LOGGER_NAME,
    StreamLogger,
)

__all__ = [
    "build_provider",
    "PROVIDERS",
    "LLMProvider",
    "LLMResult",
    "LLMError",
    "LLMRequestError",
    "LLMResponseError",
    "Message",
    "TextPart",
    "ImagePart",
    "ContentPart",
    "ChunkCallback",
    "STREAM_REASONING",
    "STREAM_CONTENT",
    "StreamLogger",
    "STREAM_LOGGER_NAME",
    "DEFAULT_FLUSH_INTERVAL",
    "text_of",
    "parse_json_payload",
    "OpenAIChatProvider",
    "OpenAIResponsesProvider",
    "AnthropicProvider",
    "AnthropicAPIError",
    "ANTHROPIC_VERSION",
    "build_openai_client",
    "ThinkingPlan",
    "resolve_thinking_plan",
    "to_openai_effort",
    "to_anthropic_effort",
    "APIProtocol",
    "ThinkingEffort",
    "ThinkingMode",
    "AIConfig",
    "SearchConfig",
    "SearchMode",
    "SearchDialect",
    "SearchToolSpec",
]


#: 协议 → Provider 实现
PROVIDERS: dict[APIProtocol, type[LLMProvider]] = {
    APIProtocol.OPENAI_CHAT: OpenAIChatProvider,
    APIProtocol.OPENAI_RESPONSES: OpenAIResponsesProvider,
    APIProtocol.ANTHROPIC: AnthropicProvider,
}


def build_provider(
    ai_cfg: AIConfig,
    search_cfg: SearchConfig,
    timeout: int = 60,
) -> LLMProvider:
    """按配置里的协议构造对应的 Provider

    :param ai_cfg: 类型化的 AI 配置
    :param search_cfg: 类型化的搜索配置
    :param timeout: 单次请求超时（秒）
    :raises LLMRequestError: 协议不受支持时
    """
    provider_cls = PROVIDERS.get(ai_cfg.api_protocol)
    if provider_cls is None:
        raise LLMRequestError(f"不支持的 API 协议: {ai_cfg.api_protocol}")
    return provider_cls(ai_cfg, search_cfg, timeout)
