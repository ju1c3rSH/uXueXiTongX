"""Provider 适配层的公共契约与中立消息模型

**为什么需要中立消息模型**

提示词层原本直接产出 OpenAI Chat 格式的 dict
（``{"role": "user", "content": [{"type": "image_url", ...}]}``），
这让「换协议」变成不可能的任务 —— 每个协议对图片块、
system 消息位置、JSON 模式的表达方式都不一样。

于是这里定义一层**协议无关**的消息模型：

* :class:`Message` —— 角色 + **有序**内容块
* :class:`TextPart` —— 纯文本
* :class:`ImagePart` —— 图片（data URL 形式）

提示词层只产出中立消息，各 Provider 负责翻译成自己的线格式。
顺序必须保留：视觉题的排版是「题干→图片→选项→图片」，
一旦打乱，模型看到的图文关系就错了。
"""

from __future__ import annotations

import logging
import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ...config import AIConfig, APIProtocol, SearchConfig, SearchDialect
from ._search_tool import (
    SearchToolSpec,
    build_search_tool_spec,
    is_tool_rejection,
    resolve_dialect,
)

__all__ = [
    "TextPart",
    "ImagePart",
    "ContentPart",
    "Message",
    "LLMResult",
    "LLMError",
    "LLMRequestError",
    "LLMResponseError",
    "LLMProvider",
    "ChunkCallback",
    "STREAM_REASONING",
    "STREAM_CONTENT",
    "text_of",
    "parse_json_payload",
]

#: 流式增量类型：模型内部的思考文本
STREAM_REASONING: str = "reasoning"
#: 流式增量类型：正式回答文本
STREAM_CONTENT: str = "content"

#: 流式回调：``(kind, text) -> None``，kind 取上面两个常量之一
ChunkCallback = Callable[[str, str], None]



@dataclass(frozen=True)
class TextPart:
    """纯文本内容块"""

    text: str


@dataclass(frozen=True)
class ImagePart:
    """图片内容块

    以 data URL 承载（``data:image/png;base64,XXXX``），
    这样中立层不必知道各家协议的图片传法（URL / base64 / 文件 id）。
    """

    data_url: str

    @property
    def media_type(self) -> str:
        """媒体类型（``image/png``），解析失败时回落为 ``image/png``"""
        match = re.match(r"^data:([^;,]+)", self.data_url or "")
        return match.group(1) if match else "image/png"

    @property
    def base64_data(self) -> str:
        """纯 base64 负载（不含 data URL 前缀）"""
        _, _, payload = (self.data_url or "").partition(",")
        return payload


#: 内容块联合类型
ContentPart = TextPart | ImagePart


@dataclass
class Message:
    """一条中立消息

    ``role`` 取 ``system`` / ``user`` / ``assistant``。
    Anthropic 协议下 system 会被提取到顶层字段，其余角色原样映射。
    """

    role: str
    parts: list[ContentPart] = field(default_factory=list)

    @classmethod
    def text(cls, role: str, text: str) -> "Message":
        """构造纯文本消息"""
        return cls(role=role, parts=[TextPart(text)])


def text_of(message: Message) -> str:
    """取出一条消息里的全部文本（忽略图片块）"""
    return "\n\n".join(p.text for p in message.parts if isinstance(p, TextPart))


@dataclass
class LLMResult:
    """一次模型调用的结果"""

    content: str
    reasoning: str | None = None
    usage: dict[str, Any] | None = None
    citations: list[dict] | None = None


class LLMError(Exception):
    """所有 Provider 异常的基类"""


class LLMRequestError(LLMError):
    """请求阶段失败（网络、鉴权、参数不被接受等）"""


class LLMResponseError(LLMError):
    """响应阶段失败（内容为空、结构不符合预期等）"""


class LLMProvider(ABC):
    """模型调用适配器

    子类只需实现两件事：把中立消息翻成自己的线格式发出去，
    再把响应翻回统一的 :class:`LLMResult`。

    ``complete`` 的 ``on_chunk`` 参数决定是否走流式：

    * ``None`` —— 一次性请求，等完整响应回来（传统路径）
    * 回调函数 —— 流式请求，每个增量实时回调一次

    两种路径返回的 :class:`LLMResult` 完全一致，调用方无需区分。
    """

    #: 本 Provider 对应的协议
    protocol: APIProtocol = APIProtocol.OPENAI_CHAT

    def __init__(
        self,
        ai_cfg: AIConfig,
        search_cfg: SearchConfig,
        timeout: int = 60,
    ) -> None:
        self.cfg = ai_cfg
        self.search_cfg = search_cfg
        self.timeout = timeout

    def complete(
        self, messages: list[Message], on_chunk: ChunkCallback | None = None
    ) -> LLMResult:
        """发起一次完整的对话补全，返回统一结构的结果

        :param messages: 中立消息列表
        :param on_chunk: 流式增量回调；传 ``None`` 则走非流式路径
        """
        spec = self._search_spec()
        try:
            return self._complete(messages, on_chunk, spec)
        except LLMRequestError as e:
            if spec is None or not is_tool_rejection(e):
                raise
            logging.warning(
                "AI 内嵌搜索工具被服务端拒绝（%s），已降级为不带搜索工具的请求",
                str(e)[:200],
            )
            return self._complete(messages, on_chunk, None)

    @abstractmethod
    def _complete(
        self,
        messages: list[Message],
        on_chunk: ChunkCallback | None,
        spec: SearchToolSpec | None,
    ) -> LLMResult:
        """按给定的搜索工具声明完成一次补全"""

    def _search_spec(self) -> SearchToolSpec | None:
        if not self.search_cfg.native_enabled:
            return None
        dialect = resolve_dialect(self.search_cfg, self.cfg.base_url, self.cfg.model)
        if dialect is SearchDialect.NONE:
            logging.warning("AI 内嵌搜索：无法识别端点方言，已跳过")
            return None
        spec = build_search_tool_spec(dialect, self.protocol, self.search_cfg.max_uses)
        if spec is None:
            logging.warning(
                "AI 内嵌搜索：%s 方言不支持当前协议 %s，已跳过",
                dialect.value,
                self.protocol.value,
            )
            return None
        return spec

    @abstractmethod
    def test_connection(self) -> str:
        """连通性自检，成功时返回一段可展示的描述文本"""

    def _require_credentials(self) -> None:
        """校验连接参数，缺失时给出可读的报错"""
        if not self.cfg.api_key:
            raise LLMRequestError("API key is empty")
        if not self.cfg.base_url:
            raise LLMRequestError("Base URL is empty")
        if not self.cfg.model:
            raise LLMRequestError("Model is empty")

    def _stream_deadline(self) -> float:
        """流式响应的总时长上限（单调时钟秒）"""
        return time.monotonic() + self.cfg.stream_max_seconds



def _strip_code_fence(text: str) -> str:
    """剥掉 markdown 代码围栏（Anthropic 等无 JSON 模式的协议常见）"""
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if len(lines) < 2:
        return stripped
    # 跳过 ```json / ``` 这种语言标记行
    body = lines[1:]
    if body and body[-1].strip().startswith("```"):
        body = body[:-1]
    return "\n".join(body).strip()


def parse_json_payload(raw: str) -> dict[str, Any]:
    """容错解析模型返回的 JSON 对象

    依次尝试：

    1. 直接 ``json.loads``
    2. 剥掉 markdown 围栏后再解析
    3. 截取首个 ``{`` 到末个 ``}`` 的片段再解析

    第 3 步很关键：Anthropic 协议没有 JSON 模式，模型偶尔会在
    JSON 前后加一段说明文字，直接 ``json.loads`` 会整批失败。
    """
    import json

    if raw is None:
        raise ValueError("响应内容为空")

    candidates: list[str] = []
    text = raw.strip()
    if text:
        candidates.append(text)
        unfenced = _strip_code_fence(text)
        if unfenced and unfenced != text:
            candidates.append(unfenced)

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed

    # 最后再试一次「掐头去尾」：取第一个 { 到最后一个 }
    for candidate in candidates:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(candidate[start : end + 1])
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed

    raise ValueError(f"响应不是合法 JSON 对象: {raw[:200]}")
