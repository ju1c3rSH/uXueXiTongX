"""
文件路径相关的工具函数
"""
import logging
import sys
from pathlib import Path

#: 内置的路径组默认值 —— 与 ``resources/toml/default_config.toml`` 的
#: ``[path_groups.*]`` 段保持一致。
#:
#: 为什么需要这份副本：``get_path_config`` 依赖 ``global_config`` 才能取到路径，
#: 而 ``global_config`` 的加载又依赖 ``static_path()`` / ``writable_path()``。
#: 一旦用户的 ``data/config.toml`` 损坏（整段被删/ 被覆盖），
#: 就没有可回退的路径定义 ——``get(name, [])`` 会退化成项目根目录，
#: 拿着目录去 ``open()`` 报 ``PermissionError: '项目根路径'``，极难定位。
#: 保留这份常量作为最后防线，同时让配置与代码的路径定义保持单一来源。
DEFAULT_CONFIG_SEGMENTS: dict[str, dict[str, list[str]]] = {
    "writable": {
        "original_questions": ["data", "temp", "html", "question.html"],
        "obf_font": ["data", "temp", "ttf", "obf_font.ttf"],
        "obf_mapping": ["data", "temp", "json", "obf_mapping.json"],
        "questions": ["data", "temp", "json", "questions.json"],
        "decoded": ["data", "temp", "json", "questions_decoded.json"],
        "qa_pairs": ["data", "temp", "json", "q&a_pairs.json"],
        "answers": ["data", "temp", "json", "final_answers.json"],
        "question_images": ["data", "temp", "images"],
    },
    "static": {
        "js_script": ["src", "main_script", "script.js"],
        "app_icon": ["src", "resources", "ico", "the_icon.ico"],
        "std_font": ["src", "resources", "ttf", "simsun.ttf"],
    },
}


def static_path(*relative_path: str) -> Path:
    """开发/打包双环境的静态路径适配"""
    root: Path = Path(getattr(sys, '_MEIPASS', str(Path.cwd()))).absolute()
    return root.joinpath(*relative_path)

def writable_path(*relative_path: str) -> Path:
    """返回可写入路径并保证父目录存在"""
    abs_path = Path.cwd().joinpath(*relative_path)
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    return abs_path

def ensure_file(path: Path) -> None:
    """确保文件存在, 不存在则创建一个空文件(path应对应临时文件).
    无后缀名的路径视为目录，创建为目录。"""
    if path.exists():
        logging.info("'%s' 已存在", path.name)
    elif path.suffix:
        path.touch(exist_ok=True)
        logging.info("文件 '%s' 创建成功", path.name)
    else:
        path.mkdir(parents=True, exist_ok=True)
        logging.info("目录 '%s' 创建成功", path.name)

def check_file(path: Path) -> None:
    """检查文件是否正常, 如果不正常则抛出警告(path应对应资源文件)"""
    if not path.exists():
        logging.warning("资源文件 '%s' 不存在, 可能影响程序表现", path.name)
    elif path.stat().st_size == 0:
        logging.warning("资源文件 '%s' 为空, 可能影响程序表现", path.name)
    else:
        logging.info("资源文件 '%s' 状态正常", path.name)
