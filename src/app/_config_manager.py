"""配置读写模块"""
import logging
from typing import Any

from .utils import global_config, save_config


class Configuration:
    """全局配置读写类"""

    def test_api_connection(self) -> tuple[bool, str]:
        """测试接口连通性，返回 (ok, message)

        刻意复用真实答题的 Provider 与请求形态 —— 各协议的参数位置差异很大
        （Chat 用 ``response_format``、Responses 用 ``text.format``、
        Anthropic 用 ``x-api-key`` 头），如果连通性测试只用一种形态，
        就会出现「连接测试通过但答题一直失败」的假阴性。
        """
        # 局部导入：避免 app 包初始化期就拉起 auto_answer 的依赖链
        from .auto_answer._llm import build_provider
        from .config import ConfigProvider

        ai_cfg = ConfigProvider.get_ai()
        if not ai_cfg.api_key:
            return False, "API key is empty"
        if not ai_cfg.base_url:
            return False, "Base URL is empty"
        if not ai_cfg.model:
            return False, "Model is empty"
        try:
            provider = build_provider(ai_cfg, ConfigProvider.get_search(), timeout=15)
            return True, provider.test_connection()
        except Exception as e:
            return False, str(e)[:200]

    def set_config(self, keys: list[str], value: Any):
        """设置配置"""
        NUMERIC_KEYS = {
            "batch_size", "retry_count", "api_timeout",
            "poll_interval_ms", "poll_max_retry", "speed",
            "temperature", "max_tokens", "thinking_budget",
        }
        key_str = '.'.join(keys)
        if keys[-1] in NUMERIC_KEYS and not isinstance(value, (int, float)):
            try:
                value = float(value) if '.' in str(value) else int(value)
            except (ValueError, TypeError):
                logging.error("[%s]应为数值，收到: %s (%s)", key_str, value, type(value).__name__)
                return
        # bool 是 int 子类，需显式排除，避免 speed=true 渲染出非法 JS 字面量
        if keys[-1] in NUMERIC_KEYS and isinstance(value, bool):
            logging.error("[%s]应为数值，收到布尔值: %s", key_str, value)
            return

        tmp: dict = global_config
        for key in keys[:-1]:
            if key not in tmp or not isinstance(tmp[key], dict):
                tmp[key] = {}
            tmp = tmp[key]
        if keys[-1] in tmp and not isinstance(tmp[keys[-1]], value.__class__):
            logging.warning(
                "[%s]出现类型变化: %s -> %s",
                '.'.join(keys),
                tmp[keys[-1]].__class__.__name__,
                value.__class__.__name__
            )
        tmp[keys[-1]] = value

    def get_config(self, *keys: str) -> Any:
        """获取配置"""
        tmp: dict | Any = global_config
        for key in keys:
            if isinstance(tmp, dict) and key in tmp:
                tmp = tmp[key]
            else:
                logging.warning("[%s]不在配置字典中", '.'.join(keys))
                return ""

        logging.info("成功获取[%s]: %s (%s)", '.'.join(keys), tmp, tmp.__class__.__name__)
        return tmp

    def commit_config(self):
        """提交配置至配置文件"""
        save_config()
