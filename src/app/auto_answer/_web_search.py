"""网络搜索模块, 为答题提供参考资料"""

import logging
import time

from ddgs import DDGS

from ..config import SearchConfig
from ._search_cleaner import CleanerConfig, SearchItem, build_context

__all__ = ["collect_search_context", "collect_search_results", "build_cleaner_config"]


def build_cleaner_config(cfg: SearchConfig) -> CleanerConfig:
    """从搜索配置构造清洗参数"""
    return CleanerConfig(
        body_max_chars=cfg.body_max_chars,
        context_max_chars=cfg.context_max_chars,
        max_items=cfg.max_items,
        dedup_threshold=cfg.dedup_threshold,
    )


def collect_search_results(
    questions: list[dict], max_results: int = 3
) -> list[SearchItem]:
    """采集原始搜索结果"""
    items: list[SearchItem] = []

    for q in questions:
        query: str = q.get("题干", "")[:100]
        if not query:
            continue
        try:
            with DDGS() as ddgs:
                results = ddgs.text(
                    query,
                    max_results=max_results,
                    safesearch="on",
                    backend="google,duckduckgo",
                    region="zh-cn",
                )
                for r in results:
                    items.append(SearchItem(
                        title=str(r.get("title", "")),
                        body=str(r.get("body", "")),
                        url=str(r.get("href", "")),
                        question=query,
                    ))
            time.sleep(1)
        except Exception as e:
            logging.warning("搜索失败: %s", e)
            continue

    return items


def collect_search_context(questions: list[dict], cfg: SearchConfig) -> str:
    """为题目搜索相关参考资料, 返回清洗排版后的紧凑上下文"""
    items = collect_search_results(questions, cfg.max_results)
    if not items:
        logging.info("搜索未获得任何结果")
        return ""

    context, stats = build_context(items, build_cleaner_config(cfg))
    logging.info(
        "搜索上下文: 原始 %d 字符 → 清洗后 %d 字符（节省 %.0f%%），"
        "结果 %d 条 → 保留 %d 条（去重 %d 条）",
        stats.raw_chars, stats.cleaned_chars, stats.saved_ratio * 100,
        stats.items_in, stats.items_out, stats.duplicates,
    )
    return context
