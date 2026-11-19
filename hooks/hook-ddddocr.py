"""PyInstaller hook: 收集 ddddocr 的 ONNX 模型。

ddddocr 按包目录定位模型，冻结后要求模型落在 <MEIPASS>/ddddocr/common_old.onnx；
PyInstaller 默认不复制第三方包的非代码资源，故需显式收集。
include_py_files=False 避免重复复制已收入 PYZ 的 .py 文件。
"""

import os

from PyInstaller.utils.hooks import collect_data_files

# 目标目录必须是 "ddddocr"，与 model_loader 里的 base_dir 推导保持一致
datas = [(src, "ddddocr") for src, _ in collect_data_files("ddddocr", include_py_files=False)]


if not any(os.path.basename(src) == "common_old.onnx" for src, _ in datas):
    raise SystemExit(
        "hook-ddddocr: 未找到 common_old.onnx，ddddocr 安装不完整，"
        "打包后 OCR 必然不可用。请检查 pip install ddddocr 是否成功。"
    )
