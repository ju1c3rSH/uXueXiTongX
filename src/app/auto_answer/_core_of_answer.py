"""答题逻辑核心, 调用OpenAI接口获取答案"""

import json
import logging
import time
from pathlib import Path
from typing import Any

from openai import OpenAI, OpenAIError
from openai.types.chat import ChatCompletionMessageParam

from ..config import AIConfig, ConfigProvider, QuizConfig
from ..utils import global_config
from ._prompt_builder import (
    build_system_prompt,
    build_user_prompt,
    build_vision_messages,
)
from ._web_search import search_for_questions


def get_openai_client(config: dict[str, str]) -> tuple[OpenAI, str]:
    """获取OpenAI客户端和模型设置

    ``max_retries=0`` 是刻意设置：openai SDK 默认会自己重试 2 次，
    而本模块外层已有业务级重试（``QuizConfig.retry_count``）。
    两者叠加会放大成 ``retry_count × 3`` 次请求 —— 每次都可能跑满
    ``api_timeout``，导致一批题目卡住数分钟，且日志里
    「服务端已返回 200 OK，客户端却判定超时并重试」的诡异现象频现。
    重试职责应只在一层，故关掉 SDK 内层重试。
    """
    api_key: str = config.get("api_key", "")
    base_url: str = config.get("base_url", "")
    model: str = config.get("model", "")

    client: OpenAI = OpenAI(
        base_url=base_url,
        api_key=api_key,
        max_retries=0,
    )
    return client, model


def chat_with_openai(
    messages: list[ChatCompletionMessageParam],
    model: str | None = None,
    ai_cfg: AIConfig | None = None,
    quiz_cfg: QuizConfig | None = None,
) -> str:
    """OpenAI交互接口

    若 ai_cfg / quiz_cfg 不传入，自动从 global_config 最新值构造（热更新）。
    若外层调用方已传入，以此处参数为准。
    """
    if ai_cfg is None:
        ai_cfg = ConfigProvider.get_ai()
    if quiz_cfg is None:
        quiz_cfg = ConfigProvider.get_quiz()

    client: OpenAI
    default_model: str
    client, default_model = get_openai_client(global_config.get("openai", {}))
    if model is None:
        model = default_model

    kwargs: dict[str, Any] = dict(
        model=model,
        messages=messages,
        timeout=quiz_cfg.api_timeout,
        response_format={"type": "json_object"},
    )
    # 无论是否开启 thinking 都要给 max_tokens 上限：
    # 不设上限时，reasoning_effort="high" 会让模型生成极长思维链，
    # 响应时间成倍增长并最终触发 api_timeout。
    kwargs["max_tokens"] = ai_cfg.max_tokens
    if ai_cfg.enable_thinking:
        # 部分推理模型不接受 temperature，与 max_tokens 同时下发会报错，
        # 故 thinking 分支只设 max_tokens。
        kwargs["reasoning_effort"] = "high"
        kwargs["extra_body"] = {"thinking": {"type": "enabled"}}
    else:
        kwargs["temperature"] = ai_cfg.temperature

    completion = client.chat.completions.create(**kwargs)
    logging.info("Input Messages: %s", messages)
    reasoning = getattr(completion.choices[0].message, "reasoning_content", None)
    if reasoning:
        logging.info("Reasoning Content: %s", reasoning)
    content = completion.choices[0].message.content
    if not content:
        raise ValueError("AI returned empty content")
    return content


def answer_questions_batch(
    questions: list[dict[str, str]],
    image_refs: list[dict[str, Any]] | None = None,
    quiz_cfg: QuizConfig | None = None,
    ai_cfg: AIConfig | None = None,
) -> str:
    """批量请求AI回答题目, 返回JSON字符串, 多次失败则返回默认答案A的JSON"""
    if quiz_cfg is None:
        quiz_cfg = ConfigProvider.get_quiz()
    if ai_cfg is None:
        ai_cfg = ConfigProvider.get_ai()

    search_context: str = ""
    course_config = global_config.get("auto_course", {})
    if course_config.get("enable_search", True):
        max_results: int = course_config.get("search_max_results", 3)
        search_context = search_for_questions(questions, max_results)

    system_prompt: str = build_system_prompt(search_context)

    openai_config = global_config.get("openai", {})
    if openai_config.get("enable_vision", False) and bool(image_refs):
        messages = build_vision_messages(questions, image_refs, search_context)
    else:
        # 统一走 build_user_prompt（含真实题号/题型），避免两份 prompt 构造逻辑漂移
        prompt: str = build_user_prompt(questions, image_refs or [])
        messages: list[ChatCompletionMessageParam] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

    for i in range(quiz_cfg.retry_count):
        logging.info(
            "第 %d/%d 次请求中（%d 题, 超时 %ds, thinking=%s）",
            i + 1, quiz_cfg.retry_count, len(questions),
            quiz_cfg.api_timeout, ai_cfg.enable_thinking,
        )
        started: float = time.monotonic()
        try:
            response = chat_with_openai(messages, ai_cfg=ai_cfg, quiz_cfg=quiz_cfg)
            data = json.loads(response)
            if not isinstance(data.get("answers"), list):
                raise ValueError("响应缺少 answers 数组")
            logging.info("批量请求成功（耗时 %.1f 秒）", time.monotonic() - started)
            return response
        except (ConnectionError, OpenAIError, TimeoutError,
                json.JSONDecodeError, ValueError) as e:
            # 打印耗时与错误类型：超时、鉴权、格式错误的表现完全不同，
            # 只打一句「请求失败」无法定位（曾出现服务端已返回 200 OK
            # 但客户端反复重试的情况）
            logging.warning(
                "第 %d/%d 次请求失败（耗时 %.1f 秒, %s）: %s",
                i + 1, quiz_cfg.retry_count, time.monotonic() - started,
                type(e).__name__, str(e)[:200],
            )

    # 重试耗尽时也不要静默填「全A」——用户看到的会是「AI 答了但全错」。
    # 明确告知降级原因，便于判断该调超时/ 关thinking / 换模型。
    logging.error(
        "本批 %d 题在 %d 次尝试后仍失败，回退为默认答案A（可在高级页调大"
        "「API Timeout」或关闭「Enable Thinking」后重试）",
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
    quiz_cfg: QuizConfig | None = None,
    ai_cfg: AIConfig | None = None,
) -> None:
    """从文件读取题目, 批量请求AI并写入带答案的json"""
    if quiz_cfg is None:
        quiz_cfg = ConfigProvider.get_quiz()
    if ai_cfg is None:
        ai_cfg = ConfigProvider.get_ai()

    with input_json_path.open(encoding="utf-8") as f:
        questions: list[dict[str, str]] = json.load(f)

    for batch_start in range(0, len(questions), quiz_cfg.batch_size):
        batch: list[dict[str, str]] = questions[batch_start : batch_start + quiz_cfg.batch_size]
        logging.info(
            "正在批量回答第 %d~%d 题",
            batch_start + 1,
            min(batch_start + quiz_cfg.batch_size, len(questions)),
        )
        batch_answer: str = answer_questions_batch(batch, image_refs, quiz_cfg=quiz_cfg, ai_cfg=ai_cfg)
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
