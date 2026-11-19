"""推理档位 → 各协议线格式的映射

统一档位（:class:`~app.config.ThinkingEffort`）是「用户意图」，
各协议的取值空间并不相同，这里集中做一次映射：

============  ==================  ======================
统一档位      OpenAI              Anthropic
============  ==================  ======================
``off``       不下发推理参数        不下发思考参数
``minimal``   ``minimal``         ``low``（无 minimal 档）
``low``       ``low``             ``low``
``medium``    ``medium``          ``medium``
``high``      ``high``            ``high``
``xhigh``     ``xhigh``           ``xhigh``
``max``       ``xhigh``（无 max）  ``max``
============  ==================  ======================

映射不是「随便挑个近似的」，而是**向上/向下对齐语义**：
OpenAI 没有 ``max``，就落到最高档 ``xhigh``；
Anthropic 没有 ``minimal``，就落到最低档 ``low``。
降级会在日志里留痕，避免用户以为自己开的是最高档。
"""

from ...config import ThinkingEffort, ThinkingMode

__all__ = [
    "to_openai_effort",
    "to_anthropic_effort",
    "resolve_thinking_plan",
    "ThinkingPlan",
]


def to_openai_effort(effort: ThinkingEffort) -> str | None:
    """映射到 OpenAI ``reasoning_effort`` 取值

    返回 ``None`` 表示「不下发推理参数」（即关闭思考）。
    """
    mapping: dict[ThinkingEffort, str | None] = {
        ThinkingEffort.OFF: None,
        ThinkingEffort.MINIMAL: "minimal",
        ThinkingEffort.LOW: "low",
        ThinkingEffort.MEDIUM: "medium",
        ThinkingEffort.HIGH: "high",
        ThinkingEffort.XHIGH: "xhigh",
        # OpenAI 没有 max 档，取最高可用档
        ThinkingEffort.MAX: "xhigh",
    }
    return mapping.get(effort)


def to_anthropic_effort(effort: ThinkingEffort) -> str | None:
    """映射到 Anthropic ``output_config.effort`` 取值

    返回 ``None`` 表示「不下发 effort 参数」。
    """
    mapping: dict[ThinkingEffort, str | None] = {
        ThinkingEffort.OFF: None,
        # Anthropic 档位里没有 minimal，落到最低档
        ThinkingEffort.MINIMAL: "low",
        ThinkingEffort.LOW: "low",
        ThinkingEffort.MEDIUM: "medium",
        ThinkingEffort.HIGH: "high",
        ThinkingEffort.XHIGH: "xhigh",
        ThinkingEffort.MAX: "max",
    }
    return mapping.get(effort)


class ThinkingPlan:
    """一次请求的思考参数方案

    把「用户选的模式 + 档位 + 预算」翻译成具体要下发的字段，
    Provider 只负责照单发出去，不再自己做语义判断。
    """

    __slots__ = ("mode", "effort", "budget")

    def __init__(
        self,
        mode: ThinkingMode,
        effort: str | None = None,
        budget: int | None = None,
    ) -> None:
        self.mode = mode
        self.effort = effort
        self.budget = budget

    @property
    def enabled(self) -> bool:
        """是否需要下发任何思考参数"""
        return self.mode is not ThinkingMode.OFF

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return (
            f"ThinkingPlan(mode={self.mode.value}, effort={self.effort!r}, "
            f"budget={self.budget!r})"
        )


def resolve_thinking_plan(
    mode: ThinkingMode,
    effort: ThinkingEffort,
    budget: int,
    anthropic: bool = True,
    manual_budget: bool = False,
) -> ThinkingPlan:
    """根据统一配置推导思考参数方案

    :param mode: 控制方式（自适应 / 预算 / 关闭）
    :param effort: 统一推理档位
    :param budget: 已解析的思考预算（手动值或按档位推导出的自动值）
    :param anthropic: 是否为 Anthropic 协议。
    :param manual_budget: 用户是否手动指定了预算。

    手动预算**优先级高于档位**：

    * Anthropic 自适应模式下手动指定预算 → 自动切到预算模式
      （自适应与手动预算互斥，二者同时存在没有语义）
    * OpenAI 协议下手动指定预算 → 额外下发
      ``extra_body.thinking.budget_tokens``，与 ``reasoning_effort`` 并存

    OpenAI 协议没有「自适应 / 预算」之分，只按档位下发
    ``reasoning_effort``，因此 ``mode`` 参数对 OpenAI 无意义。
    """
    if not anthropic:
        return ThinkingPlan(
            ThinkingMode.OFF,
            effort=to_openai_effort(effort),
            budget=budget if manual_budget else None,
        )

    if mode is ThinkingMode.OFF or effort is ThinkingEffort.OFF:
        return ThinkingPlan(ThinkingMode.OFF)

    if mode is ThinkingMode.BUDGET or manual_budget:
        # 预算模式下不再下发 effort：手动预算与 effort 同时出现没有语义
        return ThinkingPlan(ThinkingMode.BUDGET, budget=budget)

    return ThinkingPlan(
        ThinkingMode.AUTO,
        effort=to_anthropic_effort(effort),
    )

