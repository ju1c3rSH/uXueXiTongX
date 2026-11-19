"""AI 配置 —— 协议、推理档位与模型参数

本模块只描述「想要什么」，不关心「怎么把请求发出去」：
请求的协议差异（system 位置、图片块格式、JSON 模式参数、思考参数）
全部收敛在 :mod:`app.auto_answer._llm` 的 Provider 适配层。

这样划分的收益：新增一种协议只需写一个 Provider，
配置对象与 GUI 不需要知道任何厂商的请求格式细节。
"""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any


class APIProtocol(str, Enum):
    """模型接口协议

    * ``OPENAI_CHAT`` —— OpenAI Chat Completions（``/v1/chat/completions``），
      绝大多数「OpenAI 兼容」中转站都走这个协议。
    * ``OPENAI_RESPONSES`` —— OpenAI Responses（``/v1/responses``），
      官方新接口，结构化输出与推理参数的位置都和 Chat 不同。
    * ``ANTHROPIC`` —— Anthropic Messages（``/v1/messages``），
      Claude 官方协议，需要 ``x-api-key`` 与 ``anthropic-version`` 头。
    """

    OPENAI_CHAT = "openai_chat"
    OPENAI_RESPONSES = "openai_responses"
    ANTHROPIC = "anthropic"

    @classmethod
    def coerce(cls, value: Any) -> "APIProtocol":
        """把任意输入规整成合法协议枚举，未知值回落到 OpenAI Chat

        接受别名（如 ``"chat"``/``"claude"``）与大小写差异，
        避免用户手改 config.toml 后直接启动失败。
        """
        if isinstance(value, cls):
            return value
        text = str(value or "").strip().lower()
        aliases: dict[str, "APIProtocol"] = {
            "openai_chat": cls.OPENAI_CHAT,
            "openai": cls.OPENAI_CHAT,
            "chat": cls.OPENAI_CHAT,
            "chat_completions": cls.OPENAI_CHAT,
            "completions": cls.OPENAI_CHAT,
            "openai_responses": cls.OPENAI_RESPONSES,
            "responses": cls.OPENAI_RESPONSES,
            "anthropic": cls.ANTHROPIC,
            "claude": cls.ANTHROPIC,
            "messages": cls.ANTHROPIC,
        }
        resolved = aliases.get(text)
        if resolved is None:
            logging.warning("未知的 API 协议: %r，回退为 openai_chat", value)
            return cls.OPENAI_CHAT
        return resolved


class ThinkingEffort(str, Enum):
    """推理档位（统一抽象）

    各家协议的档位名称并不一致，这里给出一套跨协议的语义档位，
    由各 Provider 在发送前映射到自己的取值：

    * OpenAI：``none`` / ``minimal`` / ``low`` / ``medium`` / ``high`` / ``xhigh``
    * Anthropic：``low`` / ``medium`` / ``high`` / ``xhigh`` / ``max``

    ``OFF`` 表示完全关闭推理。
    """

    OFF = "off"
    MINIMAL = "minimal"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"

    @classmethod
    def coerce(cls, value: Any) -> "ThinkingEffort":
        """规整推理档位，未知值回落到 ``HIGH``"""
        if isinstance(value, cls):
            return value
        text = str(value or "").strip().lower()
        aliases: dict[str, "ThinkingEffort"] = {
            "off": cls.OFF,
            "none": cls.OFF,
            "disabled": cls.OFF,
            "false": cls.OFF,
            "minimal": cls.MINIMAL,
            "min": cls.MINIMAL,
            "low": cls.LOW,
            "medium": cls.MEDIUM,
            "mid": cls.MEDIUM,
            "high": cls.HIGH,
            "xhigh": cls.XHIGH,
            "x-high": cls.XHIGH,
            "extra_high": cls.XHIGH,
            "max": cls.MAX,
        }
        resolved = aliases.get(text)
        if resolved is None:
            logging.warning("未知的推理档位: %r，回退为 high", value)
            return cls.HIGH
        return resolved


class ThinkingMode(str, Enum):
    """推理控制方式

    只对 Anthropic 协议有意义（OpenAI 协议直接用档位即可）：

    * ``OFF`` —— 不下发任何思考参数。
    * ``AUTO`` —— 自适应思考：``thinking={"type": "adaptive"}`` +
      ``output_config={"effort": ...}``，由模型自行决定思考量，
      档位用来约束深度。适用于 Opus 4.7+ / Sonnet 4.6+ 等新模型。
    * ``BUDGET`` —— 固定预算：``thinking={"type": "enabled", "budget_tokens": N}``，
      兼容老模型（Opus 4.5 / Sonnet 4 等）。
    """

    OFF = "off"
    AUTO = "auto"
    BUDGET = "budget"

    @classmethod
    def coerce(cls, value: Any) -> "ThinkingMode":
        """规整推理控制方式，未知值回落到 ``AUTO``"""
        if isinstance(value, cls):
            return value
        text = str(value or "").strip().lower()
        aliases: dict[str, "ThinkingMode"] = {
            "off": cls.OFF,
            "none": cls.OFF,
            "disabled": cls.OFF,
            "auto": cls.AUTO,
            "adaptive": cls.AUTO,
            "budget": cls.BUDGET,
            "budget_tokens": cls.BUDGET,
            "manual": cls.BUDGET,
        }
        resolved = aliases.get(text)
        if resolved is None:
            logging.warning("未知的推理控制方式: %r，回退为 auto", value)
            return cls.AUTO
        return resolved


#: Anthropic 允许的最小思考预算（低于此值会被服务端拒绝）
ANTHROPIC_MIN_BUDGET: int = 1024

#: 各推理档位在「预算模式」下占 max_tokens 的比例
#:
#: 按 max_tokens 比例推导：Anthropic 要求 budget_tokens < max_tokens，固定绝对值会让档位失去区分度
_EFFORT_BUDGET_RATIO: dict[ThinkingEffort, float] = {
    ThinkingEffort.MINIMAL: 0.125,
    ThinkingEffort.LOW: 0.25,
    ThinkingEffort.MEDIUM: 0.5,
    ThinkingEffort.HIGH: 0.75,
    ThinkingEffort.XHIGH: 0.90,
    ThinkingEffort.MAX: 0.95,
}


@dataclass
class AIConfig:
    """``[openai]`` 配置段的类型化视图

    注意：``enable_thinking`` 不再是独立字段，而是由
    :attr:`thinking_effort` 推导出的只读属性 —— 避免
    「开关开着但档位是 off」这类自相矛盾的状态。
    旧的 ``enable_thinking`` 配置项仍然被 :meth:`from_dict` 读取，
    以兼容存量 config.toml。
    """

    api_key: str = ""
    base_url: str = ""
    model: str = ""
    enable_vision: bool = False
    temperature: float = 0.7
    max_tokens: int = 4096
    api_protocol: APIProtocol = APIProtocol.OPENAI_CHAT
    thinking_effort: ThinkingEffort = ThinkingEffort.HIGH
    thinking_mode: ThinkingMode = ThinkingMode.AUTO
    #: 思考预算。``0`` 表示「自动」——按推理档位与 max_tokens 推导；
    #: ``>0`` 表示「手动指定」，优先级高于档位。
    thinking_budget: int = 0
    #: 是否以流式方式输出模型思考/回答（实时打印到控制台、日志与 GUI 日志面板）
    stream_output: bool = True
    #: 流式响应的总时长上限（秒）—— 防止对端挂起导致工作线程永久占用
    stream_max_seconds: int = 300

    def __post_init__(self) -> None:
        self.api_protocol = APIProtocol.coerce(self.api_protocol)
        self.thinking_effort = ThinkingEffort.coerce(self.thinking_effort)
        self.thinking_mode = ThinkingMode.coerce(self.thinking_mode)

        if not (0 <= self.temperature <= 2):
            logging.warning("temperature=%s 超出 [0,2], 使用默认值 0.7", self.temperature)
            self.temperature = 0.7
        if self.max_tokens < 128:
            logging.warning("max_tokens=%d < 128, 使用默认值 4096", self.max_tokens)
            self.max_tokens = 4096
        if self.thinking_budget < 0:
            logging.warning("thinking_budget=%d 为负数，已重置为 0（自动）", self.thinking_budget)
            self.thinking_budget = 0
        if self.stream_max_seconds < 10:
            logging.warning(
                "stream_max_seconds=%d 过小, 使用默认值 300", self.stream_max_seconds
            )
            self.stream_max_seconds = 300

    @property
    def enable_thinking(self) -> bool:
        """是否开启推理（由档位推导，保留旧字段名以兼容调用方）"""
        return self.thinking_effort is not ThinkingEffort.OFF

    @property
    def auto_budget(self) -> bool:
        """思考预算是否为「自动」（未手动指定）"""
        return self.thinking_budget <= 0

    def resolve_budget(self) -> int:
        """算出实际使用的思考预算

        * 手动指定（``thinking_budget > 0``）→ 直接采用
        * 自动 → 按档位占 ``max_tokens`` 的比例推导，并抬到 Anthropic 最小值

        返回值**不保证**小于 ``max_tokens``：调用方（Provider）负责保证这一点。
        """
        if not self.auto_budget:
            return self.thinking_budget
        ratio = _EFFORT_BUDGET_RATIO.get(self.thinking_effort, 0.5)
        derived = int(self.max_tokens * ratio)
        return max(ANTHROPIC_MIN_BUDGET, derived)

    def get_api_temperature(self) -> float | None:
        """开启 thinking 时返回 None（API 忽略 temperature）"""
        return None if self.enable_thinking else self.temperature

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AIConfig":
        """从 ``[openai]`` 配置段构造，容忍缺失与脏值"""
        d = d or {}

        raw_effort = d.get("thinking_effort")
        if raw_effort is None:
            # 存量配置只有 enable_thinking 开关：据此推导档位
            raw_effort = "high" if d.get("enable_thinking", True) else "off"

        return cls(
            api_key=str(d.get("api_key", "") or ""),
            base_url=str(d.get("base_url", "") or ""),
            model=str(d.get("model", "") or ""),
            enable_vision=bool(d.get("enable_vision", False)),
            temperature=d.get("temperature", 0.7),
            max_tokens=d.get("max_tokens", 4096),
            api_protocol=d.get("api_protocol", APIProtocol.OPENAI_CHAT),
            thinking_effort=raw_effort,
            thinking_mode=d.get("thinking_mode", ThinkingMode.AUTO),
            thinking_budget=d.get("thinking_budget", 0),
            stream_output=bool(d.get("stream_output", True)),
            stream_max_seconds=d.get("stream_max_seconds", 300),
        )

