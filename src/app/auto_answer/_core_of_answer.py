"""答题逻辑"""

import json
import logging
import time
from pathlib import Path
from typing import Any

from ..config import AIConfig, ConfigProvider, QuizConfig, SearchConfig
from ._llm import (
    LLMError,
    Message,
    StreamLogger,
    build_provider,
    parse_json_payload,
)
from ._prompt_builder import build_messages
from ._web_search import collect_search_context


def chat_with_llm(
    messages: list[Message],
    ai_cfg: AIConfig | None = None,
    quiz_cfg: QuizConfig | None = None,
    search_cfg: SearchConfig | None = None,
    on_chunk=None,
) -> str:
    """
    若 ai_cfg / quiz_cfg / search_cfg 不传入，自动从 global_config 最新值构造（热更新）。
    若外层调用方已传入，以此处参数为准。
    """
    if ai_cfg is None:
        ai_cfg = ConfigProvider.get_ai()
    if quiz_cfg is None:
        quiz_cfg = ConfigProvider.get_quiz()
    if search_cfg is None:
        search_cfg = ConfigProvider.get_search()

    provider = build_provider(ai_cfg, search_cfg, timeout=quiz_cfg.api_timeout)
    result = provider.complete(messages, on_chunk=on_chunk)
    return result.content


def answer_questions_batch(
    questions: list[dict[str, str]],
    image_refs: list[dict[str, Any]] | None = None,
    *,
    quiz_cfg: QuizConfig | None = None,
    ai_cfg: AIConfig | None = None,
    search_cfg: SearchConfig | None = None,
) -> str:
    """批量请求AI回答题目, 返回JSON字符串, 多次失败则返回默认答案A的JSON"""
    if quiz_cfg is None:
        quiz_cfg = ConfigProvider.get_quiz()
    if ai_cfg is None:
        ai_cfg = ConfigProvider.get_ai()
    if search_cfg is None:
        search_cfg = ConfigProvider.get_search()

    search_context: str = ""
    if search_cfg.engine_enabled:
        search_context = collect_search_context(questions, search_cfg)

    messages = build_messages(
        questions,
        image_refs or [],
        search_context,
        use_vision=ai_cfg.enable_vision and bool(image_refs),
        search_cfg=search_cfg,
    )

    for i in range(quiz_cfg.retry_count):
        logging.info(
            "第 %d/%d 次请求中（%d 题, 超时 %ds, 协议=%s, 思考=%s/%s, 流式=%s, 搜索=%s）",
            i + 1, quiz_cfg.retry_count, len(questions),
            quiz_cfg.api_timeout, ai_cfg.api_protocol.value,
            ai_cfg.thinking_effort.value, ai_cfg.thinking_mode.value,
            ai_cfg.stream_output, search_cfg.mode.value,
        )
        started: float = time.monotonic()
        # 流式增量量大，用节流打印器聚合成整行，避免刷爆控制台与日志
        printer = StreamLogger() if ai_cfg.stream_output else None
        try:
            response = chat_with_llm(
                messages, ai_cfg=ai_cfg, quiz_cfg=quiz_cfg, search_cfg=search_cfg,
                on_chunk=printer if printer else None,
            )
            data = parse_json_payload(response)
            if not isinstance(data.get("answers"), list):
                raise ValueError("响应缺少 answers 数组")
            logging.info("批量请求成功（耗时 %.1f 秒）", time.monotonic() - started)
            return json.dumps(data, ensure_ascii=False)
        except (ConnectionError, LLMError, TimeoutError,
                json.JSONDecodeError, ValueError) as e:
            # 打印耗时与错误类型，超时/鉴权/格式错误的排查线索完全不同
            logging.warning(
                "第 %d/%d 次请求失败（耗时 %.1f 秒, %s）: %s",
                i + 1, quiz_cfg.retry_count, time.monotonic() - started,
                type(e).__name__, str(e)[:200],
            )
        finally:
            if printer is not None:
                # 失败时也要把已收到的增量吐出来，否则排查线索就丢了
                printer.flush()

    # 重试耗尽时明确告知降级原因，不要静默填「全A」
    logging.error(
        "本批 %d 题在 %d 次尝试后仍失败，回退为默认答案A（可在高级页调大"
        "「API Timeout」，或在 API 页调低「Thinking Effort」后重试）",
        len(questions), quiz_cfg.retry_count,
    )
    defaults = [
        {"question_id": str(q.get("题号", idx + 1)), "answer": "A"}
        for idx, q in enumerate(questions)
    ]
    return json.dumps({"answers": defaults}, ensure_ascii=False)


def answer_questions_file(
    input_json_path: Path,
    output_json_path: Path,
    image_refs: list[dict[str, Any]] | None = None,
    *,
    quiz_cfg: QuizConfig | None = None,
    ai_cfg: AIConfig | None = None,
    search_cfg: SearchConfig | None = None,
) -> None:
    """从文件读取题目, 批量请求AI并写入带答案的json"""
    if quiz_cfg is None:
        quiz_cfg = ConfigProvider.get_quiz()
    if ai_cfg is None:
        ai_cfg = ConfigProvider.get_ai()
    if search_cfg is None:
        search_cfg = ConfigProvider.get_search()

    with input_json_path.open(encoding="utf-8") as f:
        questions: list[dict[str, str]] = json.load(f)

    for batch_start in range(0, len(questions), quiz_cfg.batch_size):
        batch: list[dict[str, str]] = questions[batch_start : batch_start + quiz_cfg.batch_size]
        logging.info(
            "正在批量回答第 %d~%d 题",
            batch_start + 1,
            min(batch_start + quiz_cfg.batch_size, len(questions)),
        )
        batch_answer: str = answer_questions_batch(
            batch, image_refs, quiz_cfg=quiz_cfg, ai_cfg=ai_cfg, search_cfg=search_cfg
        )
        logging.info("AI批量答案: %s", batch_answer)
        data = json.loads(batch_answer)
        q_map = {}
        for item in data.get("answers", []):
            # 防御非 dict 条目（部分模型偶发返回字符串），避免 AttributeError 杀死整条管线
            if not isinstance(item, dict):
                logging.warning("跳过非对象答案条目: %r", item)
                continue
            q_map[str(item.get("question_id", ""))] = item.get("answer", "")
        for q in batch:
            q["AI答案"] = q_map.get(str(q.get("题号", "")), "ERROR")
        # 仅在还有后续批次时等待，避免最后一批白等一次
        if batch_start + quiz_cfg.batch_size < len(questions):
            time.sleep(2)
    with output_json_path.open("w", encoding="utf-8") as f:
        json.dump(questions, f, ensure_ascii=False, indent=4)
    logging.info("已生成 %s", output_json_path)


def extract_simple_answers(input_json_path: Path, output_json_path: Path) -> None:
    """简化答案, 生成最终json"""
    with input_json_path.open(encoding="utf-8") as f:
        questions: list[dict[str, str]] = json.load(f)

    result: list[dict[str, str]] = [
        {"question_id": q.get("题号", ""), "answer": q.get("AI答案", "")}
        for q in questions
        if "AI答案" in q
    ]

    with output_json_path.open("w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=4)
    logging.info("已生成 %s", output_json_path)
