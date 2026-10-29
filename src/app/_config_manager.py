"""配置读写模块"""
import logging
from typing import Any

from openai import OpenAI

from .utils import global_config, save_config


class Configuration:
    """全局配置读写类"""

    def test_api_connection(self) -> tuple[bool, str]:
        """测试 OpenAI 兼容接口连通性，返回 (ok, message)

        刻意带上 ``response_format`` 与 ``max_retries=0`` —— 与真实答题
        请求保持一致：某些模型不带该参数时能返回 200，却会在 JSON Mode
        下失败，造成「连接测试通过但答题一直失败」的假阴性。
        """
        cfg: dict = global_config.get("openai", {})
        api_key: str = cfg.get("api_key", "")
        base_url: str = cfg.get("base_url", "")
        model: str = cfg.get("model", "")
        if not api_key:
            return False, "API key is empty"
        if not base_url:
            return False, "Base URL is empty"
        try:
            client = OpenAI(
                base_url=base_url, api_key=api_key, timeout=15, max_retries=0
            )
            client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": "Say OK"}],
                max_tokens=16,
                response_format={"type": "json_object"},
            )
            return True, f"OK ({model})"
        except Exception as e:
            return False, str(e)[:200]

    def set_config(self, keys: list[str], value: Any):
        """设置配置"""
        NUMERIC_KEYS = {
            "batch_size", "retry_count", "api_timeout",
            "poll_interval_ms", "poll_max_retry", "speed",
            "temperature", "max_tokens",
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
