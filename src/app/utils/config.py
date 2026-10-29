"""
配置文件读写模块
负责加载、保存配置文件至全局字典 global_config
包含
"""
import copy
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


#: 必须存在的配置段。缺失任意一项都会让程序无法正常功能化
#: （例如缺 path_groups 会导致 get_path_config 退化成项目根目录）。
REQUIRED_SECTIONS: tuple[str, ...] = (
    "metadata", "openai", "auto_course", "quiz", "network", "ui", "theme",
    "path_groups",
)


def _repair_config() -> bool:
    """补全配置中缺失的段落，返回是否发生了修改

    配置「能解析但内容残缺」是一类容易被忽略的损坏：比如某次写盘被打断、
    或用户手工编辑时删掉了整段。此时程序能启动，但会在后续以
    ``PermissionError: '项目根路径'`` 这类极难定位的形式失败。
    这里对缺失段落做自愈：仅补缺失项，保留用户已有的配置值。
    """
    default_doc: dict = tomlkit.loads(_load_default_content())
    missing: list[str] = [
        section for section in REQUIRED_SECTIONS if section not in global_config
    ]
    if not missing:
        return False

    logging.warning("配置缺少段落: %s，将从默认配置补全", missing)
    for section in missing:
        # 嵌套表（如 theme.aoguchi / path_groups.static）必须先有父表节点，
        # 否则 tomlkit 序列化时会因缺少父表而整段丢弃——
        # 表现为「补全日志打了，但文件里仍找不到该段」。
        # 这里用深拷贝脱离 default_doc 的引用，避免残留子节点。
        global_config[section] = copy.deepcopy(dict(default_doc[section]))

    try:
        save_config()
        logging.info("配置已自动补全并写回 %s", CONFIG_PATH)
    except Exception:
        logging.exception("补全后写回配置失败（本次仅在内存中生效）")
    return True


def init_config() -> None:
    """初始化配置toml至 global_config"""
    logging.info("正在加载配置文件 (路径: %s)", CONFIG_PATH)
    global_config.clear()

    try:
        with CONFIG_PATH.open("rb") as f:
            global_config.update(tomlkit.load(f))
            logging.info("配置文件加载成功 (路径: %s)", CONFIG_PATH)
        # 能解析不代表完整：残缺配置同样致命，这里主动补全
        _repair_config()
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
    """输入路径组名称和路径名称, 从配置中获取并返回对应绝对路径

    配置损坏时（如 path_groups 段被误删/ 覆盖），``get(name, [])`` 会返回空列表，
    此时 ``Path(root).joinpath()`` 退化为「项目根目录本身」—— 拿着目录去open()
    会抛出难以理解的 ``PermissionError: [Errno 13] ... '项目根路径'``。
    故这里显式校验，把故障定位回配置层。
    """
    group_name: str = "static" if static else "writable"
    path_groups: dict = global_config.get("path_groups", {})
    group: dict = path_groups.get(group_name, {}) or {}
    segments: list[str] = group.get(name) or []

    if not segments:
        from ..utils.file_path import DEFAULT_CONFIG_SEGMENTS
        fallback: list[str] = DEFAULT_CONFIG_SEGMENTS.get(group_name, {}).get(name, [])
        if fallback:
            logging.warning(
                "配置缺少 [path_groups.%s].%s，已回退到内置默认路径 %s",
                group_name, name, fallback,
            )
            segments = fallback
        else:
            raise KeyError(
                f"配置缺少路径定义 [path_groups.{group_name}].{name}，"
                f"且无内置默认值可回退。请检查 {CONFIG_PATH}"
            )

    result_path: Path = static_path(*segments) if static else writable_path(*segments)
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
