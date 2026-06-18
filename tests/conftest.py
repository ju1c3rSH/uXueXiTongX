import sys
from pathlib import Path
from unittest.mock import MagicMock

# Ensure src/ is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

# Mock heavy native modules that may cause DLL errors on test machines
for mod_name in ("onnxruntime", "ddddocr"):
    if mod_name not in sys.modules:
        sys.modules[mod_name] = MagicMock()
