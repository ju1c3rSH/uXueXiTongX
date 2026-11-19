from __future__ import annotations

import html
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit

__all__ = [
    "SearchItem",
    "CleanerConfig",
    "CleanStats",
    "build_context",
    "clean_text",
    "clean_url",
    "similarity",
    "terms",
]



#: HTML 标签
_TAG_RE = re.compile(r"<[^>]{0,200}>")

#: 零宽字符（复制粘贴时常见，完全不携带信息）
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")

#: 控制字符（保留 \n \t 由空白归一化统一处理）
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

#: 连续空白
_WHITESPACE_RE = re.compile(r"\s+")

#: 样板句
_BOILERPLATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:点击|点此|戳此)\s*(?:查看|阅读|下载)(?:原文|详情|全文)?\s*[:：]?\s*"),
    re.compile(r"(?:阅读全文|查看更多|更多资讯|相关阅读|推荐阅读|热门推荐|猜你喜欢)\s*[:：]?\s*"),
    re.compile(r"(?:责任编辑|编辑|校对|来源|转载自|出自)\s*[:：]\s*\S+.*$"),
    re.compile(r"(?:版权所有|版权声明|免责声明|未经授权[^，。]*)[\s\S]*$"),
    re.compile(r"(?:举报|投诉|反馈|侵权)[^\n]{0,24}$"),
)

#: URL 跟踪参数（对模型毫无价值，只增加 token）
_TRACKING_PARAMS: frozenset[str] = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "utm_name", "spm", "scm", "from", "from_source", "share_token",
    "ref", "referrer", "referer", "source", "src", "channel",
    "fbclid", "gclid", "msclkid", "yclid", "igshid", "dclid",
    "scene", "clicktime", "enterid", "ascene", "devicetype", "version",
    "nettype", "sessionid", "session_id", "sid", "wx_header", "_t",
    "timestamp", "timestamp_", "share_from", "timestamp",
})

#: 标题与正文分隔符（比 markdown 的 ** 更省 token）
_FIELD_SEP: str = "｜"


@dataclass
class SearchItem:
    """一条原始搜索结果"""

    title: str
    body: str
    url: str = ""
    #: 该结果对应的题干（用于相关性打分）
    question: str = ""


@dataclass
class CleanerConfig:
    """清洗参数"""

    #: 单条正文最大字符数
    body_max_chars: int = 200
    #: 整段上下文的字符预算
    context_max_chars: int = 2000
    #: 最多保留多少条
    max_items: int = 10
    #: 正文相似度超过此值视为重复（0~1）
    dedup_threshold: float = 0.8


@dataclass
class CleanStats:
    """清洗统计（用于日志与效果对比）"""

    raw_chars: int = 0
    cleaned_chars: int = 0
    items_in: int = 0
    items_out: int = 0
    duplicates: int = 0

    @property
    def saved_ratio(self) -> float:
        """节省比例（0~1）"""
        if self.raw_chars <= 0:
            return 0.0
        return max(0.0, 1.0 - self.cleaned_chars / self.raw_chars)




def strip_html(text: str) -> str:
    """去 HTML 标签并还原实体"""
    if not text:
        return ""
    result = _TAG_RE.sub(" ", text)
    result = html.unescape(result)
    # 处理双重转义（&amp;lt;p&amp;gt;）
    result = _TAG_RE.sub(" ", result)
    return html.unescape(result)


def normalize_whitespace(text: str) -> str:
    """归一化空白：折叠连续空白、剔零宽与控制字符"""
    if not text:
        return ""
    result = _ZERO_WIDTH_RE.sub("", text)
    result = result.replace("\u3000", " ")
    result = _CONTROL_RE.sub(" ", result)
    result = _WHITESPACE_RE.sub(" ", result)
    return result.strip()


def remove_boilerplate(text: str) -> str:
    """删除样板句（点击查看原文 / 责任编辑 / 免责声明 等）"""
    if not text:
        return ""
    result = text
    for pattern in _BOILERPLATE_PATTERNS:
        result = pattern.sub("", result)
    return result.strip()


def clean_text(text: str) -> str:
    """完整的文本清洗：标签 → 实体 → 样板句 → 空白"""
    return normalize_whitespace(remove_boilerplate(strip_html(text)))


def clean_url(url: str) -> str:
    """URL 规范化：去协议、去 www.、去跟踪参数"""
    if not url:
        return ""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip()[:120]

    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/")

    kept = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(kept)

    if host:
        # 不用 urlunsplit：netloc 为空时它会产出 "//host/path" 这种多斜杠前缀
        result = f"{host}{path}"
        return f"{result}?{query}" if query else result
    return f"{path}?{query}" if query else path




def _ngrams(text: str, n: int = 3) -> set[str]:
    """字符 n-gram 集合（忽略空白）"""
    compact = re.sub(r"\s+", "", text)
    if len(compact) < n:
        return {compact} if compact else set()
    return {compact[i:i + n] for i in range(len(compact) - n + 1)}


def similarity(left: str, right: str, n: int = 3) -> float:
    """两段文本的字符 n-gram Jaccard 相似度（0~1）

    用于识别「同一篇内容、不同站点转载」这类近似重复。
    """
    a, b = _ngrams(left, n), _ngrams(right, n)
    if not a or not b:
        return 0.0
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def terms(text: str) -> set[str]:
    """抽取关键词集合

    英文按单词，中文按「单字 + 相邻双字」——
    中文分词依赖词典太重，而双字组合已经足够区分题目主题。
    """
    if not text:
        return set()
    lowered = text.lower()
    result: set[str] = set(re.findall(r"[a-z0-9]{2,}", lowered))
    for run in re.findall(r"[\u4e00-\u9fff]+", lowered):
        result.update(run)
        result.update(run[i:i + 2] for i in range(len(run) - 1))
    return result


def relevance(item: SearchItem) -> float:
    """结果与题干的相关度（越高越相关）"""
    question_terms = terms(item.question)
    if not question_terms:
        return 0.0
    item_terms = terms(f"{item.title} {item.body}")
    if not item_terms:
        return 0.0
    # 用平方根归一化：题干越长，分母增长越慢，避免长题干把分数压平
    return len(question_terms & item_terms) / (len(question_terms) ** 0.5)




def _dedup(items: list[SearchItem], threshold: float) -> tuple[list[SearchItem], int]:
    """去重：标题精确匹配 + 正文近似匹配

    近似重复时保留**正文更长**的那条（信息量更大）。
    """
    kept: list[SearchItem] = []
    seen_titles: set[str] = set()
    duplicates = 0

    for item in items:
        title_key = re.sub(r"\s+", "", item.title).lower()
        if title_key and title_key in seen_titles:
            duplicates += 1
            continue

        merged = False
        for existing in kept:
            if similarity(existing.body, item.body) > threshold:
                duplicates += 1
                if len(item.body) > len(existing.body):
                    existing.body = item.body
                    existing.title = item.title or existing.title
                    existing.url = item.url or existing.url
                merged = True
                break
        if merged:
            continue

        seen_titles.add(title_key)
        kept.append(item)
    return kept, duplicates


def build_context(
    items: list[SearchItem], config: CleanerConfig | None = None
) -> tuple[str, CleanStats]:
    """把原始搜索结果加工成可直接进提示词的紧凑上下文

    :param items: 原始搜索结果
    :param config: 清洗参数
    :return: (上下文文本, 清洗统计)
    """
    config = config or CleanerConfig()
    stats = CleanStats(items_in=len(items))

    cleaned: list[SearchItem] = []
    for item in items:
        stats.raw_chars += len(item.title) + len(item.body) + len(item.url)
        body = clean_text(item.body)
        title = clean_text(item.title)
        if not body and not title:
            continue
        cleaned.append(SearchItem(
            title=title,
            body=body,
            url=clean_url(item.url),
            question=item.question,
        ))

    if not cleaned:
        return "", stats

    deduped, duplicates = _dedup(cleaned, config.dedup_threshold)
    stats.duplicates = duplicates

    # 相关度排序（分数相同时保持原顺序，稳定排序）
    ranked = sorted(
        enumerate(deduped), key=lambda pair: (-relevance(pair[1]), pair[0])
    )
    ordered = [item for _, item in ranked]

    lines: list[str] = []
    used = 0
    for item in ordered:
        if len(lines) >= config.max_items:
            break
        body = item.body[: config.body_max_chars]
        if len(item.body) > config.body_max_chars:
            body = body.rstrip() + "…"
        domain = item.url.split("/")[0] if item.url else ""
        head = item.title or body[:24]
        line = f"- {head}{_FIELD_SEP}{body}"
        if domain:
            line += f"（{domain}）"
        # 预算判定：整行放不下就停（保留已命中的高分结果）
        if used + len(line) + 1 > config.context_max_chars:
            break
        lines.append(line)
        used += len(line) + 1

    stats.items_out = len(lines)
    context = "\n".join(lines)
    stats.cleaned_chars = len(context)
    return context, stats
