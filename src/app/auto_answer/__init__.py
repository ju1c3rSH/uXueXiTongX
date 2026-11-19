"""自动化答题模块

答题管线分为两个阶段，边界清晰：

* **异步阶段** :func:`collect_stage` —— 只做 IO（读原始载荷、下载图片、OCR、写题库文件），
  其中图片下载/OCR 天然需要 ``await``。
* **同步阶段** :func:`solve_stage` —— 纯 CPU/网络重活（字体反查映射、AI 批量作答），
  **必须**是普通 ``def``，由调用方放进 ``asyncio.to_thread`` 执行。

这样划分的理由：``asyncio.to_thread`` 只能接受同步可调用对象。若把协程传进去，
它会返回一个从未被 await 的 coroutine 对象，管线体一行都不会执行，且不会有任何报错——
这正是此前 ``quizData`` 答题链路静默失效的根因。
"""

__all__ = ["collect_stage", "solve_stage", "run_pipeline", "PipelinePaths", "CollectedQuiz"]

import asyncio
import base64
import dataclasses
import json
import logging
import shutil
from pathlib import Path
from typing import Any

import aiofiles

from ..config import AIConfig, ConfigProvider, QuizConfig
from ..utils import get_path_config as get_path
from ._core_of_answer import answer_questions_file, extract_simple_answers
from ._create_map import create_font_mapping
from ._depry_question import decode_questions
from ._extract_html import (
    extract_font_from_html,
    extract_questions_from_html,
    looks_like_font,
)
from ._image_processor import ImageProcessor


@dataclasses.dataclass(frozen=True)
class PipelinePaths:
    """答题管线涉及的全部文件路径，集中解析一次避免散落的 get_path 调用"""

    std_font: Path
    raw_payload: Path
    obf_font: Path
    obf_mapping: Path
    questions: Path
    decoded: Path
    qa_pairs: Path
    answers: Path
    image_dir: Path

    @classmethod
    def resolve(cls) -> "PipelinePaths":
        return cls(
            std_font=get_path(True, "std_font"),
            raw_payload=get_path(False, "original_questions"),
            obf_font=get_path(False, "obf_font"),
            obf_mapping=get_path(False, "obf_mapping"),
            questions=get_path(False, "questions"),
            decoded=get_path(False, "decoded"),
            qa_pairs=get_path(False, "qa_pairs"),
            answers=get_path(False, "answers"),
            image_dir=get_path(False, "question_images"),
        )


@dataclasses.dataclass
class CollectedQuiz:
    """异步阶段的产物：题库 + 图片引用，交给同步阶段消费"""

    questions: list[dict[str, Any]]
    image_refs: list[dict[str, Any]]


async def _read_payload(path: Path) -> str:
    async with aiofiles.open(path, encoding="utf-8") as f:
        return await f.read()


async def _write_questions(questions: list[dict[str, Any]], path: Path) -> None:
    async with aiofiles.open(path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(questions, ensure_ascii=False, indent=2))


def _is_quiz_data(raw: str) -> bool:
    """判断载荷是否为 JS 端 extractQuizData 产出的结构化 JSON（而非原始 HTML）"""
    return raw.lstrip().startswith("{")


def _persist_font_from_base64(font_base64: str, ttf_path: Path) -> bool:
    """保存 JS 传来的 font-cxsecret 字体 base64。

    必须校验字节确实是字体：JS 取不到字体时只会给出空串或垃圾数据，
    若不校验就会落盘一个 0 字节的 obf_font.ttf，随后 TTFont() 抛
    "Not a TrueType or OpenType font"，让整条答题管线在字体解密阶段崩掉。
    """
    if not font_base64:
        return False
    try:
        font_bytes = base64.b64decode(font_base64)
    except Exception as e:
        logging.warning("混淆字体 base64 解码失败，将回退 HTML 提取: %s", e)
        return False
    if not looks_like_font(font_bytes):
        logging.warning(
            "混淆字体数据非法（%d 字节），将回退 HTML 提取", len(font_bytes)
        )
        return False
    ttf_path.write_bytes(font_bytes)
    return True


def _persist_font_from_html(raw: str, ttf_path: Path) -> None:
    try:
        extract_font_from_html(raw, ttf_path)
    except Exception as e:
        logging.warning("HTML 字体提取失败，将以无字体方式作答: %s", e)


def _normalize_questions(raw_questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """统一 JS 端与 HTML 端的字段命名，屏蔽上游结构差异"""
    return [
        {
            "题号": q.get("题号", ""),
            "题型": q.get("题型", ""),
            "题干": q.get("题干", ""),
            "选项": q.get("选项", []),
        }
        for q in raw_questions
    ]


async def collect_stage(paths: PipelinePaths | None = None) -> CollectedQuiz:
    """异步阶段：解析原始载荷 → 题目列表 + 图片引用（已 OCR），并落盘题库

    仅包含真正需要 await 的 IO；不含任何 CPU 密集或阻塞网络调用。
    """
    paths = paths or PipelinePaths.resolve()
    raw = await _read_payload(paths.raw_payload)

    if _is_quiz_data(raw):
        try:
            payload: dict = json.loads(raw)
        except json.JSONDecodeError as e:
            logging.error("quizData 载荷不是合法 JSON: %s", e)
            payload = {}

        if not _persist_font_from_base64(payload.get("fontBase64", ""), paths.obf_font):
            # HTML 兜底仅能从 iframe 源码提取；raw 是 JSON，搜 CSS 会落空并留下坏字体文件
            html_fallback = payload.get("html", "")
            if not html_fallback or not _persist_font_from_html(html_fallback, paths.obf_font):
                logging.warning(
                    "未获取到 font-cxsecret 字体, 反混淆不可用, 题目将以原始混淆文本提交"
                )

        # JS 端已按文档顺序嵌入 [图片#N]，此处必须原序处理才能保证占位符不错位
        processor = ImageProcessor(paths.image_dir)
        image_refs = await processor.process_images(payload.get("images", []))
        questions = _normalize_questions(
            [
                {
                    "题号": q.get("num", ""),
                    "题型": q.get("type", ""),
                    "题干": q.get("stem", ""),
                    "选项": q.get("options", []),
                }
                for q in payload.get("questions", [])
            ]
        )
    else:
        _persist_font_from_html(raw, paths.obf_font)
        processor = ImageProcessor(paths.image_dir)
        processed_html, image_refs = await processor.process(raw)
        questions = _normalize_questions(extract_questions_from_html(processed_html))

    await _write_questions(questions, paths.questions)
    logging.info("题目已解析完成，共 %d 题 → %s", len(questions), paths.questions)
    return CollectedQuiz(questions=questions, image_refs=image_refs)


def _decode_font(paths: PipelinePaths) -> None:
    """字体反查 + 反混淆；任何失败都降级为"原始文本"提交，而不是让整条管线崩掉"""
    try:
        create_font_mapping(paths.obf_font, paths.std_font, paths.obf_mapping)
        decode_questions(paths.questions, paths.decoded, paths.obf_mapping)
    except Exception:
        logging.warning("字体解密失败，将以原始文本提交答题", exc_info=True)
        shutil.copy2(str(paths.questions), str(paths.decoded))


def solve_stage(
    collected: CollectedQuiz,
    paths: PipelinePaths | None = None,
    quiz_cfg: QuizConfig | None = None,
    ai_cfg: AIConfig | None = None,
) -> None:
    """同步阶段：解密题目 → 请求 AI 作答 → 产出最终答案 JSON

    必须是同步函数：内部含字体 OCR 映射与 AI 网络请求等阻塞操作，
    调用方负责用 ``asyncio.to_thread`` 卸载到工作线程。
    """
    paths = paths or PipelinePaths.resolve()
    quiz_cfg = quiz_cfg or ConfigProvider.get_quiz()
    ai_cfg = ai_cfg or ConfigProvider.get_ai()

    _decode_font(paths)
    answer_questions_file(
        paths.decoded,
        paths.qa_pairs,
        collected.image_refs,
        quiz_cfg=quiz_cfg,
        ai_cfg=ai_cfg,
    )
    extract_simple_answers(paths.qa_pairs, paths.answers)


async def run_pipeline() -> None:
    """端到端答题管线（协程入口）

    供已在事件循环中的调用方（如 WebSocket handler）使用：
    异步阶段就地 await，同步阶段卸载到工作线程，避免阻塞事件循环
    导致 WebSocket keepalive 超时断连。
    """
    paths = PipelinePaths.resolve()
    collected = await collect_stage(paths)
    await asyncio.to_thread(solve_stage, collected, paths)
