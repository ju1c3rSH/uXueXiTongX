import os

from PyInstaller.utils.hooks import collect_dynamic_libs

EXCLUDE_DLLS = {"onnxruntime.dll", "onnxruntime_providers_shared.dll"}

binaries = [
    (src, dest) for src, dest in collect_dynamic_libs("onnxruntime")
    if os.path.basename(src) not in EXCLUDE_DLLS
]
