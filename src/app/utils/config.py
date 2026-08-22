"""
配置文件读写模块
负责加载、保存配置文件至全局字典 global_config
包含
"""
import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Final

import tomlkit
from tomlkit.exceptions import TOMLKitError

from .file_path import static_path, writable_path

DEFAULT_CONFIG_PATH: Final[Path] = static_path("src", "resources", "toml", "default_config.toml")
# 默认配置文件路径, 硬编码在此处, 如非必要请勿修改
CONFIG_PATH: Final[Path] = writable_path("data", "config.toml")

global_config: dict[str, Any] = {}
"""由配置toml生成的全局作用域字典"""

_config_lock = threading.Lock()


def _load_default_content() -> str:
    with DEFAULT_CONFIG_PATH.open("r", encoding="utf-8") as default_f:
        return default_f.read()


def init_config() -> None:
    """初始化配置toml至 global_config"""
    logging.info("正在加载配置文件 (路径: %s)", CONFIG_PATH)
    global_config.clear()

    try:
        with CONFIG_PATH.open("rb") as f:
            global_config.update(tomlkit.load(f))
            logging.info("配置文件加载成功 (路径: %s)", CONFIG_PATH)
    except FileNotFoundError:  # 程序首次运行时会发生
        default_content = _load_default_content()
        with CONFIG_PATH.open("w", encoding="utf-8") as f:
            f.write(default_content)
        global_config.update(tomlkit.loads(default_content))
        logging.info("未找到配置文件, 已创建默认配置文件 (路径: %s)", CONFIG_PATH)
    except (TOMLKitError, OSError) as e:
        # 配置损坏(如写入中途崩溃)：备份后回退默认配置，保证程序可启动
        backup = CONFIG_PATH.with_suffix(".toml.bak")
        logging.error("配置文件解析失败(%s), 尝试回退默认配置", e)
        try:
            data = CONFIG_PATH.read_bytes()
            backup.write_bytes(data)
            logging.info("已将损坏的配置备份至 %s", backup)
        except OSError:
            logging.warning("损坏配置备份失败, 将直接覆盖")
        default_content = _load_default_content()
        with CONFIG_PATH.open("w", encoding="utf-8") as f:
            f.write(default_content)
        global_config.update(tomlkit.loads(default_content))
        logging.info("已重建默认配置文件 (路径: %s)", CONFIG_PATH)

def get_path_config(static: bool, name: str) -> Path:
    """输入路径组名称和路径名称, 从配置中获取并返回对应绝对路径"""
    path_groups: dict = global_config.get("path_groups", {})
    result_path: Path = (
        static_path(*path_groups.get("static", {}).get(name, []))
        if static else writable_path(*path_groups.get("writable", {}).get(name, []))
    )
    logging.info("成功获取路径: {'%s' : %s}", name, result_path)
    return result_path

def save_config() -> None:
    """保存字典至配置toml（临时文件 + 原子替换，避免写一半损坏）"""
    with _config_lock:
        try:
            content = tomlkit.dumps(global_config).encode("utf-8")
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                dir=str(CONFIG_PATH.parent), prefix=".config_", suffix=".tmp"
            )
            try:
                with os.fdopen(fd, "wb") as tmp_f:
                    tmp_f.write(content)
                os.replace(tmp_name, CONFIG_PATH)
            except BaseException:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            logging.info("配置文件已保存")
        except PermissionError as e:  # 一般不会发生
            logging.error("保存配置文件失败,请检查路径正确性以及程序权限: %s", e)
        except OSError as e:
            logging.error("保存配置文件失败: %s", e)
