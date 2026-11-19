"""共享 OCR 引擎: ddddocr + 可选 LaTeX OCR"""

import asyncio
import logging
import threading
from io import BytesIO

import ddddocr
from PIL import Image

HAS_LATEX = False
_latex_ocr_cls = None
try:
    from pix2tex.cli import LatexOCR  # type: ignore[import-untyped]
    _latex_ocr_cls = LatexOCR
    HAS_LATEX = True
except ImportError:
    pass


class OcrEngine:
    _instance: "OcrEngine | None" = None
    _instance_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "OcrEngine":
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def __init__(self):
        # _lock 同时保护模型初始化与识别调用：避免多线程重复加载同一模型
        self._lock = threading.Lock()
        self._ocr = None
        self._ocr_failed = False
        self._latex_ocr = None
        self._latex_tried = False

    @property
    def available(self) -> bool:
        return self._ocr is not None

    @property
    def has_latex(self) -> bool:
        return self._latex_ocr is not None

    def ensure_ready(self) -> bool:
        with self._lock:
            return self._ensure_ocr()

    def _ensure_ocr(self) -> bool:
        """
        按需加载 ddddocr
        """
        if self._ocr is not None:
            return True
        if self._ocr_failed:
            return False
        try:
            self._ocr = ddddocr.DdddOcr(show_ad=False)
            return True
        except Exception as e:
            self._ocr_failed = True
            logging.warning("OCR 引擎初始化失败, 图片与字形识别将被跳过: %s", e)
            return False

    def _ensure_latex(self):
        """按需加载 LaTeX OCR
        """
        if self._latex_ocr is not None or self._latex_tried:
            return self._latex_ocr
        self._latex_tried = True
        if not HAS_LATEX:
            return None
        try:
            self._latex_ocr = _latex_ocr_cls()
        except Exception as e:
            logging.warning("LaTeX OCR 初始化失败: %s", e)
        return self._latex_ocr

    def recognize_sync(self, img_bytes: bytes) -> str:
        """同步识别。模型不可用时返回空字符串，绝不向上抛异常。"""
        with self._lock:
            if not self._ensure_ocr():
                return ""
            try:
                return self._ocr.classification(img_bytes) or ""
            except Exception as e:
                logging.warning("OCR 识别失败: %s", e)
                return ""

    async def recognize(self, img_bytes: bytes, is_latex: bool = False) -> str:
        if is_latex:
            with self._lock:
                latex_ocr = self._ensure_latex()
            if latex_ocr is not None:
                loop = asyncio.get_running_loop()
                try:
                    img = Image.open(BytesIO(img_bytes))
                    result = await loop.run_in_executor(None, latex_ocr, img)
                    if result:
                        return result
                except Exception:
                    pass
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self.recognize_sync, img_bytes)
