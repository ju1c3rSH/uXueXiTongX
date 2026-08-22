import logging
from dataclasses import dataclass
from typing import Any


@dataclass
class BehaviorConfig:
    poll_interval_ms: int = 100
    poll_max_retry: int = 50
    continue_after_completion: bool = False

    def __post_init__(self):
        # 手动编辑 toml 时可能写成字符串型数值，先做类型归一化再校验
        for field in ("poll_interval_ms", "poll_max_retry"):
            value = getattr(self, field)
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                try:
                    setattr(self, field, int(float(value)))
                except (TypeError, ValueError):
                    logging.warning("%s=%r 类型非法, 使用默认值", field, value)
                    setattr(self, field, 100 if field == "poll_interval_ms" else 50)

        if self.poll_interval_ms < 10:
            logging.warning("poll_interval_ms=%d < 10, 使用默认值 100", self.poll_interval_ms)
            self.poll_interval_ms = 10
        if self.poll_max_retry < 1:
            logging.warning("poll_max_retry=%d < 1, 使用默认值 50", self.poll_max_retry)
            self.poll_max_retry = 50

        if not isinstance(self.continue_after_completion, bool):
            self.continue_after_completion = str(self.continue_after_completion).lower() in ("true", "1", "yes")

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "BehaviorConfig":
        return cls(
            poll_interval_ms=d.get("poll_interval_ms", 100),
            poll_max_retry=d.get("poll_max_retry", 50),
            continue_after_completion=d.get("continue_after_completion", False),
        )
