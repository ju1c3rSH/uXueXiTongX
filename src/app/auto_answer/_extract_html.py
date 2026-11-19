"""从 HTML 中提取题目和字体"""
import base64
import logging
import re
from pathlib import Path

from bs4 import BeautifulSoup
from bs4.element import Tag

# 合法字体的文件头签名（TrueType / OTF / TrueType Collection）
_FONT_SIGNATURES = (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf")


def looks_like_font(data: bytes) -> bool:
    """校验字节是否为字体文件。

    背景：JS 取不到字体时会给出空/垃圾数据，若不做校验就会落盘一个 0 字节
    的 obf_font.ttf，随后 TTFont() 抛 "Not a TrueType or OpenType font"，
    让整条答题管线在字体解密阶段崩掉。
    """
    return bool(data) and any(data.startswith(sig) for sig in _FONT_SIGNATURES)


def extract_font_from_html(html_content: str, output_ttf_path: Path) -> bool:
    """从 HTML 内容中提取 font-cxsecret 字体并保存为 ttf 文件

    兼容多种写法：
      - font-family: font-cxsecret / 'font-cxsecret' / "font-cxsecret"，分号可有可无
      - src: url('data:application/font-ttf;charset=utf-8;base64,xxx')
             / url("data:...") / url(data:...)
      - @font-face 内 font-family 与 src 的先后顺序
    """
    blocks = re.findall(r"@font-face\s*\{[^}]*\}", html_content, re.IGNORECASE)
    for block in blocks:
        if not re.search(
            r"font-family\s*:\s*['\"]?\s*font-cxsecret", block, re.IGNORECASE
        ):
            continue
        matched = re.search(r"base64,([A-Za-z0-9+/=]+)", block)
        if not matched:
            continue
        try:
            font_bytes = base64.b64decode(matched.group(1))
        except Exception as e:
            logging.warning("font-cxsecret base64 解码失败: %s", e)
            continue
        if not looks_like_font(font_bytes):
            logging.warning(
                "font-cxsecret 数据不是合法字体（%d 字节），已忽略", len(font_bytes)
            )
            continue
        output_ttf_path.write_bytes(font_bytes)
        logging.info(
            "已提取 base64 并保存为字体文件 %s (%d 字节)",
            output_ttf_path.name,
            len(font_bytes),
        )
        return True

    logging.warning("未检测到 font-cxsecret 的 base64 字体数据")
    return False

def extract_questions_from_html(html_content: str) -> list[dict]:
    """从 HTML 内容中提取题目数据"""
    soup = BeautifulSoup(html_content, "html.parser")
    questions = []
    for q in soup.find_all("div", class_="TiMu newTiMu"):  # 很难想通直接拿拼音命名的理由
        if not isinstance(q, Tag):
            continue  # 跳过非Tag类型
        num_tag = q.find("i", class_="fl")
        num = num_tag.text.strip() if num_tag and num_tag.text else ""
        type_span = q.find("span", class_="newZy_TItle")
        qtype = type_span.text.strip() if type_span and type_span.text else ""
        stem_div = q.find("div", class_="fontLabel")
        stem = stem_div.get_text(separator="", strip=True) if stem_div else ""
        options = []
        for li in q.find_all("li"):
            opt = li.get_text(separator="", strip=True)
            options.append(opt)
        questions.append({
            "题号": num,
            "题型": qtype,
            "题干": stem,
            "选项": options
        })
    return questions
