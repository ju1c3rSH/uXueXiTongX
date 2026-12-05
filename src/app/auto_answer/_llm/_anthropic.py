"""Anthropic Messages 协议适配器

Claude 的 Messages 协议与 OpenAI 差异较大：

* 鉴权头是 ``x-api-key`` + ``anthropic-version``，不是 ``Authorization: Bearer``
* ``system`` 是顶层字段，不是消息数组里的一项
* 图片要传 base64 源（``{"type": "base64", ...}``），不是 URL
* **没有 JSON 模式** —— 结构化输出只能靠提示词约束
* 思考参数分两代：``budget_tokens``（手动预算）与
  ``output_config.effort`` + ``thinking.type=adaptive``（自适应）

实现选择：用 ``httpx`` 直接发请求，而不是引入 ``anthropic`` SDK。
理由是 Messages API 的请求面很小（约 40 行），
而 SDK 会给打包体积、依赖树和 PyInstaller 隐藏导入都带来成本；
``httpx`` 早已是 ``openai`` 的传递依赖，无需新增任何包。

流式：走 SSE（``text/event-stream``），逐条解析 ``content_block_delta`` 事件。
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import httpx

from ...config import AIConfig, APIProtocol, SearchConfig, ThinkingMode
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
from ._effort import ThinkingPlan, resolve_thinking_plan
from ._search_tool import SearchToolSpec

__all__ = ["AnthropicProvider", "AnthropicAPIError", "ANTHROPIC_VERSION"]


#: Anthropic API 版本头。新协议特性（adaptive thinking / output_config）依赖它
ANTHROPIC_VERSION: str = "2023-06-01"

#: 判定「服务端是因为不认识思考参数而拒绝」的关键词
_THINKING_REJECT_HINTS = ("thinking", "adaptive", "effort", "output_config", "budget_tokens")

#: 判定「服务端不认识 display 字段而拒绝」的关键词
_DISPLAY_REJECT_HINTS = ("display",)


class AnthropicAPIError(LLMRequestError):
    """Anthropic 服务端返回了错误响应"""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code
        self.message = message


def _extract_error_message(response: httpx.Response) -> str:
    """从错误响应里取出可读的错误说明"""
    try:
        payload = response.json()
    except ValueError:
        return (response.text or "")[:300]
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            return str(error.get("message", payload))[:300]
        if error:
            return str(error)[:300]
    return str(payload)[:300]


def _build_endpoint(base_url: str) -> str:
    """把用户填的 Base URL 规整成 Messages 接口地址"""
    url = (base_url or "").strip().rstrip("/")
    if not url:
        raise LLMRequestError("Base URL is empty")
    if url.endswith("/v1/messages"):
        return url
    if url.endswith("/v1"):
        return f"{url}/messages"
    return f"{url}/v1/messages"


def _to_anthropic_payload(
    messages: list[Message],
) -> tuple[str, list[dict[str, Any]]]:
    """中立消息 → (system 文本, messages 数组)"""
    system_chunks: list[str] = []
    chat: list[dict[str, Any]] = []

    for message in messages:
        if message.role == "system":
            system_chunks.append(text_of(message))
            continue

        blocks: list[dict[str, Any]] = []
        for part in message.parts:
            if isinstance(part, TextPart):
                # Anthropic 拒绝空文本块
                if part.text.strip():
                    blocks.append({"type": "text", "text": part.text})
            else:
                blocks.append({
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": part.media_type,
                        "data": part.base64_data,
                    },
                })
        if blocks:
            chat.append({"role": message.role, "content": blocks})

    return "\n\n".join(system_chunks), chat


def _citations_of_block(block: dict[str, Any]) -> list[dict[str, str]]:
    citations: list[dict[str, str]] = []
    for citation in block.get("citations") or []:
        if not isinstance(citation, dict):
            continue
        citations.append({
            "url": str(citation.get("url", "") or ""),
            "title": str(citation.get("title", "") or ""),
        })
    return citations


class AnthropicProvider(LLMProvider):
    """Anthropic Messages 协议"""

    protocol = APIProtocol.ANTHROPIC

    def __init__(
        self,
        ai_cfg: AIConfig,
        search_cfg: SearchConfig,
        timeout: int = 60,
    ) -> None:
        super().__init__(ai_cfg, search_cfg, timeout)
        self._endpoint = _build_endpoint(ai_cfg.base_url)


    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.cfg.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
            # 同时带 x-api-key 与 Authorization，兼容官方与自建网关
            "authorization": f"Bearer {self.cfg.api_key}",
        }

    def _build_payload(
        self,
        messages: list[Message],
        plan: ThinkingPlan,
        max_tokens: int,
        display_thinking: bool = True,
        spec: SearchToolSpec | None = None,
    ) -> dict[str, Any]:
        system, chat = _to_anthropic_payload(messages)
        payload: dict[str, Any] = {
            "model": self.cfg.model,
            "max_tokens": max_tokens,
            "messages": chat,
        }
        if system:
            payload["system"] = system
        if spec is not None and spec.tools:
            payload["tools"] = spec.tools

        if plan.mode is ThinkingMode.AUTO:
            thinking: dict[str, Any] = {"type": "adaptive"}
            if display_thinking:
                # 新模型默认 display="omitted" 不发思考增量，需显式要求摘要
                thinking["display"] = "summarized"
            payload["thinking"] = thinking
            if plan.effort:
                payload["output_config"] = {"effort": plan.effort}
        elif plan.mode is ThinkingMode.BUDGET and plan.budget:
            thinking = {"type": "enabled", "budget_tokens": plan.budget}
            if display_thinking:
                thinking["display"] = "summarized"
            payload["thinking"] = thinking
        return payload

    def _plan(self) -> ThinkingPlan:
        return resolve_thinking_plan(
            mode=self.cfg.thinking_mode,
            effort=self.cfg.thinking_effort,
            budget=self.cfg.resolve_budget(),
            anthropic=True,
            manual_budget=not self.cfg.auto_budget,
        )

    def _effective_max_tokens(self, plan: ThinkingPlan) -> int:
        """算出可用的输出上限

        Anthropic 要求 ``budget_tokens < max_tokens``，否则服务端直接 400。
        当用户把 ``max_tokens`` 设得比预算还小时（例如 max_tokens=1000、
        预算=2048），这里以预算为准抬高上限 —— 否则整个预算模式不可用，
        而「静默把预算压到 0」会退化成「没有思考」，同样违背用户意图。
        """
        max_tokens = self.cfg.max_tokens
        if plan.mode is ThinkingMode.BUDGET and plan.budget:
            max_tokens = max(max_tokens, plan.budget + 1)
        elif plan.mode is ThinkingMode.AUTO:
            # 自适应思考的思考量由模型决定，至少留出一点思考空间
            max_tokens = max(max_tokens, 1024)
        return max_tokens


    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = httpx.post(
                self._endpoint,
                json=payload,
                headers=self._headers(),
                timeout=self.timeout,
            )
        except httpx.TimeoutException as e:
            raise LLMRequestError(f"请求超时（{self.timeout}s）: {e}") from e
        except httpx.HTTPError as e:
            raise LLMRequestError(f"网络请求失败: {e}") from e

        if response.status_code >= 400:
            raise AnthropicAPIError(
                response.status_code, _extract_error_message(response)
            )
        try:
            data = response.json()
        except ValueError as e:
            raise LLMResponseError(
                f"响应不是合法 JSON: {(response.text or '')[:200]}"
            ) from e
        if not isinstance(data, dict):
            raise LLMResponseError(f"响应结构异常: {str(data)[:200]}")
        return data

    def _post_with_fallback(self, payload: dict[str, Any]) -> dict[str, Any]:
        """发送请求；若服务端不认自适应思考参数，自动降级为预算模式重试一次

        Anthropic 各代模型对思考参数的接受度差异极大：
        Opus 4.7/4.8 直接拒绝 ``thinking.type=adaptive``（400），
        而 Opus 4.5 / Sonnet 4 只认 ``budget_tokens``。
        用户很难记住哪档模型支持哪种模式，这里做一次**有明确日志**的降级，
        而不是让请求直接失败。
        """
        try:
            return self._post(payload)
        except AnthropicAPIError as e:
            if not self._is_rejection(e, _THINKING_REJECT_HINTS):
                raise
            budget = self.cfg.resolve_budget()
            if budget <= 0:
                raise

            logging.warning(
                "模型拒绝了自适应思考参数（%s），已自动降级为预算模式"
                "（budget_tokens=%d）。如需固定行为，请在 API 页把"
                "「思考方式」改为「预算」",
                e.message[:160], budget,
            )
            fallback = self._build_payload(
                _messages_from_payload(payload),
                ThinkingPlan(ThinkingMode.BUDGET, budget=budget),
                payload.get("max_tokens", self.cfg.max_tokens),
            )
            if payload.get("tools"):
                fallback["tools"] = payload["tools"]
            return self._post(fallback)

    @staticmethod
    def _is_rejection(error: AnthropicAPIError, hints: tuple[str, ...]) -> bool:
        if error.status_code != 400:
            return False
        lowered = (error.message or "").lower()
        return any(hint in lowered for hint in hints)


    def _complete(
        self,
        messages: list[Message],
        on_chunk: ChunkCallback | None,
        spec: SearchToolSpec | None,
    ) -> LLMResult:
        self._require_credentials()
        if on_chunk is None:
            return self._complete_blocking(messages, spec)
        return self._complete_stream(messages, on_chunk, spec)

    def _complete_blocking(
        self, messages: list[Message], spec: SearchToolSpec | None
    ) -> LLMResult:
        plan = self._plan()
        payload = self._build_payload(
            messages, plan, self._effective_max_tokens(plan), spec=spec
        )
        data = self._post_with_fallback(payload)

        logging.info("Input Messages: %s", messages)
        text, reasoning, citations = self._parse_content(data)
        if not text:
            raise LLMResponseError("AI returned empty content")
        return LLMResult(content=text, reasoning=reasoning, citations=citations)

    def _complete_stream(
        self,
        messages: list[Message],
        on_chunk: ChunkCallback,
        spec: SearchToolSpec | None,
    ) -> LLMResult:
        """流式请求：解析 SSE，逐条吐出思考与回答增量"""
        plan = self._plan()
        payload = self._build_payload(
            messages, plan, self._effective_max_tokens(plan), spec=spec
        )
        text_parts, reasoning_parts = self._stream_sse(payload, on_chunk)

        content = "".join(text_parts).strip()
        if not content:
            raise LLMResponseError("AI returned empty content")
        return LLMResult(content=content, reasoning="".join(reasoning_parts) or None)

    def _stream_sse(
        self, payload: dict[str, Any], on_chunk: ChunkCallback
    ) -> tuple[list[str], list[str]]:
        """消费 SSE 事件流，返回 (回答片段, 思考片段)"""
        deadline = self._stream_deadline()
        text_parts: list[str] = []
        reasoning_parts: list[str] = []

        try:
            with httpx.stream(
                "POST",
                self._endpoint,
                json=payload,
                headers=self._headers(),
                timeout=self.timeout,
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    raise AnthropicAPIError(
                        response.status_code, _extract_error_message(response)
                    )
                for line in response.iter_lines():
                    if time.monotonic() > deadline:
                        raise LLMRequestError(
                            f"流式响应超过 {self.cfg.stream_max_seconds} 秒上限，已中止"
                        )
                    if not line or not line.startswith("data:"):
                        continue
                    body = line[5:].strip()
                    if not body or body == "[DONE]":
                        continue
                    try:
                        event = json.loads(body)
                    except ValueError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    if event.get("type") != "content_block_delta":
                        continue
                    delta = event.get("delta") or {}
                    delta_type = delta.get("type")
                    if delta_type == "thinking_delta":
                        piece = str(delta.get("thinking", ""))
                        if piece:
                            reasoning_parts.append(piece)
                            on_chunk(STREAM_REASONING, piece)
                    elif delta_type == "text_delta":
                        piece = str(delta.get("text", ""))
                        if piece:
                            text_parts.append(piece)
                            on_chunk(STREAM_CONTENT, piece)
        except httpx.TimeoutException as e:
            raise LLMRequestError(f"流式请求超时（{self.timeout}s）: {e}") from e
        except httpx.HTTPError as e:
            raise LLMRequestError(f"网络请求失败: {e}") from e

        return text_parts, reasoning_parts

    @staticmethod
    def _parse_content(
        data: dict[str, Any],
    ) -> tuple[str, str | None, list[dict[str, str]] | None]:
        """从非流式响应里取出文本与思考内容"""
        text_parts: list[str] = []
        thinking_parts: list[str] = []
        citations: list[dict[str, str]] = []
        for block in data.get("content", []) or []:
            if not isinstance(block, dict):
                continue
            block_type = block.get("type")
            if block_type == "text":
                text_parts.append(str(block.get("text", "")))
                citations.extend(_citations_of_block(block))
            elif block_type == "thinking":
                thinking_parts.append(str(block.get("thinking", "")))

        reasoning = "\n".join(thinking_parts) if thinking_parts else None
        if reasoning:
            logging.info("Reasoning Content: %s", reasoning)
        return "".join(text_parts).strip(), reasoning, citations or None

    def test_connection(self) -> str:
        self._require_credentials()
        plan = self._plan()
        payload = self._build_payload(
            [Message.text("user", "Say OK")], plan, self._effective_max_tokens(plan)
        )
        self._post_with_fallback(payload)
        return f"OK ({self.cfg.model})"


def _messages_from_payload(payload: dict[str, Any]) -> list[Message]:
    """把 payload 还原成中立消息（仅用于降级重试时复用原始内容）

    降级路径只关心「消息内容不变、只换思考参数」，
    因此这里直接搬运原始 messages/system，不做二次翻译。
    """
    messages: list[Message] = []
    system = payload.get("system")
    if system:
        messages.append(Message.text("system", str(system)))
    for item in payload.get("messages", []) or []:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", "user"))
        parts: list[Any] = []
        content = item.get("content")
        if isinstance(content, str):
            parts.append(TextPart(content))
        elif isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    parts.append(TextPart(str(block.get("text", ""))))
                elif block.get("type") == "image":
                    source = block.get("source") or {}
                    parts.append(ImagePart(
                        f"data:{source.get('media_type', 'image/png')};"
                        f"base64,{source.get('data', '')}"
                    ))
        messages.append(Message(role=role, parts=parts))
    return messages
