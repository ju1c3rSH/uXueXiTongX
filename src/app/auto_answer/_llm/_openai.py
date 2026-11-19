"""OpenAI 协议适配器

同一套中立消息，分别翻译成两种线格式：

* :class:`OpenAIChatProvider` —— ``/v1/chat/completions``
  结构化输出走 ``response_format``，推理参数走 ``reasoning_effort``。
* :class:`OpenAIResponsesProvider` —— ``/v1/responses``
  结构化输出走 ``text.format``，推理参数走 ``reasoning.effort``，
  输出上限叫 ``max_output_tokens`` 而不是 ``max_tokens``。

两者的参数位置**不通用**：Responses 里传 ``response_format`` 会被拒绝，
Chat 里传 ``text.format`` 同样会被拒绝。这就是把它们拆成两个 Provider
而不是一个 Provider 加分支的原因。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from openai import OpenAI

from ...config import AIConfig, APIProtocol
from ._base import (
    STREAM_CONTENT,
    STREAM_REASONING,
    ChunkCallback,
    ImagePart,
    LLMProvider,
    LLMRequestError,
    LLMResponseError,
    LLMResult,
    Message,
    TextPart,
    text_of,
)
from ._effort import ThinkingPlan, resolve_thinking_plan, to_openai_effort

__all__ = ["OpenAIChatProvider", "OpenAIResponsesProvider", "build_openai_client"]


def build_openai_client(cfg: AIConfig) -> OpenAI:
    """构造 OpenAI SDK 客户端

    ``max_retries=0`` 是刻意设置：openai SDK 默认会自己重试 2 次，
    而本模块外层已有业务级重试（``QuizConfig.retry_count``）。
    两者叠加会放大成 ``retry_count × 3`` 次请求 —— 每次都可能跑满
    ``api_timeout``，导致一批题目卡住数分钟。
    重试职责应只在一层，故关掉 SDK 内层重试。
    """
    return OpenAI(
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        max_retries=0,
    )


def _needs_thinking_extra_body(base_url: str) -> bool:
    """判断是否需要下发 Kimi/DeepSeek 风格的 ``thinking`` 扩展字段

    ``extra_body={"thinking": {"type": "enabled"}}`` 是国产模型
    （月之暗面 / DeepSeek 等 OpenAI 兼容站）的私有扩展。
    OpenAI 官方与 Azure OpenAI 会对未知请求字段直接返回 400，
    因此对官方端点不下发该字段。
    """
    host = (base_url or "").lower()
    strict_hosts = ("api.openai.com", "openai.azure.com")
    return not any(h in host for h in strict_hosts)


def _to_chat_messages(messages: list[Message]) -> list[dict[str, Any]]:
    """中立消息 → Chat Completions ``messages``"""
    result: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "system":
            result.append({"role": "system", "content": text_of(message)})
            continue

        has_image = any(isinstance(p, ImagePart) for p in message.parts)
        if not has_image:
            # 纯文本时保持「字符串 content」的原始形态：
            # 部分兼容站对 list-of-blocks 形式的兼容度并不一致
            result.append({"role": message.role, "content": text_of(message)})
            continue

        content: list[dict[str, Any]] = []
        for part in message.parts:
            if isinstance(part, TextPart):
                content.append({"type": "text", "text": part.text})
            else:
                content.append({"type": "image_url", "image_url": {"url": part.data_url}})
        result.append({"role": message.role, "content": content})
    return result


def _to_responses_input(messages: list[Message]) -> list[dict[str, Any]]:
    """中立消息 → Responses ``input``"""
    result: list[dict[str, Any]] = []
    for message in messages:
        has_image = any(isinstance(p, ImagePart) for p in message.parts)
        if not has_image:
            result.append({"role": message.role, "content": text_of(message)})
            continue

        content: list[dict[str, Any]] = []
        for part in message.parts:
            if isinstance(part, TextPart):
                content.append({"type": "input_text", "text": part.text})
            else:
                content.append({"type": "input_image", "image_url": part.data_url})
        result.append({"role": message.role, "content": content})
    return result


def _extract_reasoning_from_output(output: Any) -> str | None:
    """从 Responses 的 ``output`` 数组里抽出推理摘要（可能不存在）"""
    if not output:
        return None
    chunks: list[str] = []
    for item in output:
        # reasoning 条目里带 summary 列表
        summary = getattr(item, "summary", None)
        if summary:
            for piece in summary:
                text = getattr(piece, "text", None)
                if text:
                    chunks.append(text)
    return "\n".join(chunks) if chunks else None


class OpenAIChatProvider(LLMProvider):
    """OpenAI Chat Completions 协议"""

    protocol = APIProtocol.OPENAI_CHAT

    def _client(self) -> OpenAI:
        return build_openai_client(self.cfg)

    def _plan(self) -> ThinkingPlan:
        return resolve_thinking_plan(
            mode=self.cfg.thinking_mode,
            effort=self.cfg.thinking_effort,
            budget=self.cfg.resolve_budget(),
            anthropic=False,
            manual_budget=not self.cfg.auto_budget,
        )

    def _request_kwargs(self, messages: list[Message]) -> dict[str, Any]:
        cfg = self.cfg
        kwargs: dict[str, Any] = dict(
            model=cfg.model,
            messages=_to_chat_messages(messages),
            timeout=self.timeout,
            response_format={"type": "json_object"},
            # 必须设 max_tokens，否则高档推理的超长思维链会触发 api_timeout
            max_tokens=cfg.max_tokens,
        )
        if cfg.enable_thinking:
            effort = to_openai_effort(cfg.thinking_effort)
            if effort:
                kwargs["reasoning_effort"] = effort
            if _needs_thinking_extra_body(cfg.base_url):
                # 部分推理模型不接受 temperature，与 max_tokens 同时下发会报错，
                # 故 thinking 分支只设 max_tokens。
                thinking: dict[str, Any] = {"type": "enabled"}
                plan = self._plan()
                if plan.budget:
                    # 手动指定思考预算（DeepSeek/Qwen 风格字段）
                    thinking["budget_tokens"] = plan.budget
                kwargs["extra_body"] = {"thinking": thinking}
        else:
            kwargs["temperature"] = cfg.temperature
        return kwargs

    def complete(
        self, messages: list[Message], on_chunk: ChunkCallback | None = None
    ) -> LLMResult:
        self._require_credentials()
        kwargs = self._request_kwargs(messages)

        if on_chunk is None:
            completion = self._client().chat.completions.create(**kwargs)
            logging.info("Input Messages: %s", messages)
            message = completion.choices[0].message
            reasoning = getattr(message, "reasoning_content", None)
            if reasoning:
                logging.info("Reasoning Content: %s", reasoning)
            content = message.content
            if not content:
                raise LLMResponseError("AI returned empty content")
            return LLMResult(content=content, reasoning=reasoning)

        return self._complete_stream(messages, kwargs, on_chunk)

    def _complete_stream(
        self, messages: list[Message], kwargs: dict[str, Any], on_chunk: ChunkCallback
    ) -> LLMResult:
        """流式请求：实时吐出思考与回答增量"""
        kwargs["stream"] = True
        deadline = self._stream_deadline()
        content_parts: list[str] = []
        reasoning_parts: list[str] = []

        logging.info("Input Messages: %s", messages)
        stream = self._client().chat.completions.create(**kwargs)
        for chunk in stream:
            if time.monotonic() > deadline:
                raise LLMRequestError(
                    f"流式响应超过 {self.cfg.stream_max_seconds} 秒上限，已中止"
                )
            if not getattr(chunk, "choices", None):
                continue
            delta = chunk.choices[0].delta
            reasoning = getattr(delta, "reasoning_content", None)
            if reasoning:
                reasoning_parts.append(reasoning)
                on_chunk(STREAM_REASONING, reasoning)
            content = getattr(delta, "content", None)
            if content:
                content_parts.append(content)
                on_chunk(STREAM_CONTENT, content)

        text = "".join(content_parts)
        if not text:
            raise LLMResponseError("AI returned empty content")
        return LLMResult(content=text, reasoning="".join(reasoning_parts) or None)

    def test_connection(self) -> str:
        self._require_credentials()
        kwargs: dict[str, Any] = dict(
            model=self.cfg.model,
            messages=[{"role": "user", "content": "Say OK"}],
            timeout=min(self.timeout, 15),
            max_tokens=16,
            response_format={"type": "json_object"},
        )
        if self.cfg.enable_thinking:
            effort = to_openai_effort(self.cfg.thinking_effort)
            if effort:
                kwargs["reasoning_effort"] = effort
        else:
            kwargs["temperature"] = self.cfg.temperature

        try:
            self._client().chat.completions.create(**kwargs)
        except Exception as e:
            raise LLMRequestError(str(e)[:200]) from e
        return f"OK ({self.cfg.model})"


class OpenAIResponsesProvider(LLMProvider):
    """OpenAI Responses 协议"""

    protocol = APIProtocol.OPENAI_RESPONSES

    def _client(self) -> OpenAI:
        return build_openai_client(self.cfg)

    def _request_kwargs(self, messages: list[Message]) -> dict[str, Any]:
        cfg = self.cfg
        kwargs: dict[str, Any] = dict(
            model=cfg.model,
            input=_to_responses_input(messages),
            timeout=self.timeout,
            # Responses 的结构化输出参数在 text.format，而不是 response_format
            text={"format": {"type": "json_object"}},
            # Responses 里输出上限叫 max_output_tokens
            max_output_tokens=cfg.max_tokens,
        )
        if cfg.enable_thinking:
            effort = to_openai_effort(cfg.thinking_effort)
            if effort:
                kwargs["reasoning"] = {"effort": effort}
        else:
            kwargs["temperature"] = cfg.temperature
        return kwargs

    def complete(
        self, messages: list[Message], on_chunk: ChunkCallback | None = None
    ) -> LLMResult:
        self._require_credentials()
        kwargs = self._request_kwargs(messages)

        if on_chunk is None:
            response = self._client().responses.create(**kwargs)
            logging.info("Input Messages: %s", messages)
            reasoning = _extract_reasoning_from_output(getattr(response, "output", None))
            if reasoning:
                logging.info("Reasoning Content: %s", reasoning)
            content = getattr(response, "output_text", None)
            if not content:
                raise LLMResponseError("AI returned empty content")
            return LLMResult(content=content, reasoning=reasoning)

        return self._complete_stream(messages, kwargs, on_chunk)

    def _complete_stream(
        self, messages: list[Message], kwargs: dict[str, Any], on_chunk: ChunkCallback
    ) -> LLMResult:
        """流式请求：实时吐出推理摘要与回答增量"""
        kwargs["stream"] = True
        deadline = self._stream_deadline()
        content_parts: list[str] = []
        reasoning_parts: list[str] = []

        logging.info("Input Messages: %s", messages)
        stream = self._client().responses.create(**kwargs)
        for event in stream:
            if time.monotonic() > deadline:
                raise LLMRequestError(
                    f"流式响应超过 {self.cfg.stream_max_seconds} 秒上限，已中止"
                )
            event_type = getattr(event, "type", "")
            if event_type == "response.reasoning_summary_text.delta":
                delta = getattr(event, "delta", "") or ""
                if delta:
                    reasoning_parts.append(delta)
                    on_chunk(STREAM_REASONING, delta)
            elif event_type == "response.output_text.delta":
                delta = getattr(event, "delta", "") or ""
                if delta:
                    content_parts.append(delta)
                    on_chunk(STREAM_CONTENT, delta)

        text = "".join(content_parts)
        if not text:
            raise LLMResponseError("AI returned empty content")
        return LLMResult(content=text, reasoning="".join(reasoning_parts) or None)

    def test_connection(self) -> str:
        self._require_credentials()
        kwargs: dict[str, Any] = dict(
            model=self.cfg.model,
            input=[{"role": "user", "content": "Say OK"}],
            timeout=min(self.timeout, 15),
            max_output_tokens=16,
            text={"format": {"type": "json_object"}},
        )
        if self.cfg.enable_thinking:
            effort = to_openai_effort(self.cfg.thinking_effort)
            if effort:
                kwargs["reasoning"] = {"effort": effort}
        else:
            kwargs["temperature"] = self.cfg.temperature

        try:
            self._client().responses.create(**kwargs)
        except Exception as e:
            raise LLMRequestError(str(e)[:200]) from e
        return f"OK ({self.cfg.model})"
