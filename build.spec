# -*- mode: python ; coding: utf-8 -*-

import os
import sys
from importlib.util import find_spec


def _package_dir(name: str) -> str:
    """定位包目录，且**不执行包代码**。

    直接 ``import onnxruntime`` 会在构建进程里加载它的 DLL；若构建机上同时存在
    多份 CRT（PyQt5 自带的旧 vcruntime 与系统版本），DLL 初始化可能失败，
    让打包在读取 spec 阶段就中断。``find_spec`` 只做路径查找，不触发包初始化。
    """
    spec = find_spec(name)
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit(f"build.spec: 找不到 {name} 包，请先安装依赖")
    return list(spec.submodule_search_locations)[0]


_onnx_capi = os.path.join(_package_dir("onnxruntime"), "capi")

block_cipher = None

datas = [
    ("src/resources", "src/resources"),
    ("src/main_script", "src/main_script"),
    # gui_fluent 包内模块的 __file__ 指向 MEIPASS/gui_fluent/...，故目标目录不带 src 前缀
    ("src/gui_fluent/i18n/translations.json", "gui_fluent/i18n"),
]

a = Analysis(
    ["src/main.py"],
    pathex=[],
    binaries=[
        # Correct vcruntime DLLs → overwrite PyQt5's old copies in Qt5\bin\
        ("C:\\Windows\\System32\\vcruntime140.dll", "PyQt5\\Qt5\\bin"),
        ("C:\\Windows\\System32\\vcruntime140_1.dll", "PyQt5\\Qt5\\bin"),
        ("C:\\Windows\\System32\\msvcp140.dll", "PyQt5\\Qt5\\bin"),
        ("C:\\Windows\\System32\\MSVCP140_1.dll", "PyQt5\\Qt5\\bin"),
        # onnxruntime core DLLs → EXE root (for .pyd LoadLibrary resolution)
        (os.path.join(_onnx_capi, "onnxruntime.dll"), "."),
        (os.path.join(_onnx_capi, "onnxruntime_providers_shared.dll"), "."),
    ],
    datas=datas,
    hiddenimports=[
        "app",
        "app.utils",
        "app.config._search_config",
        "app._config_manager",
        "app._driver_manager",
        "app.auto_answer",
        "app.auto_answer._ocr_engine",
        "app.auto_answer._image_processor",
        "app.auto_answer._prompt_builder",
        "app.auto_answer._create_map",
        "app.auto_answer._depry_question",
        "app.auto_answer._core_of_answer",
        "app.auto_answer._llm",
        "app.auto_answer._llm._base",
        "app.auto_answer._llm._effort",
        "app.auto_answer._llm._openai",
        "app.auto_answer._llm._anthropic",
        "app.auto_answer._llm._stream_logger",
        "app.auto_answer._llm._search_tool",
        "app.auto_answer._search_cleaner",
        "app.auto_answer._extract_html",
        "app.auto_answer._web_search",
        "ddddocr",
        "ddgs",
        "fontTools",
        "PIL",
        "PIL._tkinter_finder",
        "aiohttp",
        "websockets",
        "openai",
        "httpx",
        "bs4",
        "tomlkit",
        "yarl",
        "multidict",
        "frozenlist",
    ],
    hookspath=["hooks"],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6.Qt3DCore",
        "PySide6.Qt3DInput",
        "PySide6.Qt3DLogic",
        "PySide6.Qt3DRender",
        "PySide6.QtBluetooth",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtGraphs",
        "PySide6.QtGrpc",
        "PySide6.QtHelp",
        "PySide6.QtHttpServer",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtNfc",
        "PySide6.QtOpenGL",
        "PySide6.QtOpenGLWidgets",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.QtPositioning",
        "PySide6.QtPrintSupport",
        "PySide6.QtProtobuf",
        "PySide6.QtRemoteObjects",
        "PySide6.QtScxml",
        "PySide6.QtSensors",
        "PySide6.QtSerialPort",
        "PySide6.QtSpatialAudio",
        "PySide6.QtStateMachine",
        "PySide6.QtSvg",
        "PySide6.QtSvgWidgets",
        "PySide6.QtTest",
        "PySide6.QtVirtualKeyboard",
        "PySide6.QtWebChannel",
        "PySide6.QtWebEngine",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebView",
        "PySide6.QtXml",
        "scipy",
        "scipy.libs",
        "pandas",
        "matplotlib",
        "torch",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    # PyInstaller 6 的 one-folder 标准写法：二进制/数据交给 COLLECT 放进 _internal/，
    # EXE 只保留引导器与入口脚本。
    # 若在此处传入 a.binaries / a.datas，PyInstaller 会把它们追加成 PKG 归档嵌入 EXE
    # （即 onefile 行为），导致：每次启动都要把 ~165MB 解压到 %TEMP%，
    # 同时 COLLECT 又在外层复制一份 _internal/ —— 磁盘翻倍且启动变慢。
    exclude_binaries=True,
    name="uXueXiTongX",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="src/resources/ico/the_icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="uXueXiTongX",
)
