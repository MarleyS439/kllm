# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Lightweight Markdown + Pygments code block renderer for Qt QTextBrowser.
"""
import html
import re
from typing import List, Tuple

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name

from kllm.i18n import _


CODE_BLOCK_RE = re.compile(r"```([a-zA-Z0-9_+\-#.]*)\n(.*?)```", re.DOTALL)


def extract_code_blocks(markdown_text: str) -> List[Tuple[str, str]]:
    """Return list of (language, code) tuples from fenced code blocks."""
    blocks = []
    for match in CODE_BLOCK_RE.finditer(markdown_text or ""):
        lang = (match.group(1) or "text").strip()
        code = match.group(2).rstrip("\n")
        blocks.append((lang, code))
    return blocks


def _highlight_code(code: str, lang: str, dark: bool) -> str:
    try:
        lexer = get_lexer_by_name(lang, stripall=False) if lang else TextLexer()
    except Exception:
        lexer = TextLexer()

    style_name = "monokai" if dark else "friendly"
    bg = "#1b1e20" if dark else "#f4f5f6"
    border = "#3daee9" if dark else "#bdc3c7"
    header_bg = "#232629" if dark else "#e3e6e8"
    header_fg = "#95a5a6" if dark else "#555a5e"

    formatter = HtmlFormatter(
        noclasses=True,
        nowrap=True,
        style=style_name,
    )
    highlighted = highlight(code, lexer, formatter).rstrip("\n")
    lang_label = html.escape(lang.upper() if lang else _("Code").upper())
    return (
        f'<table width="100%" cellspacing="0" cellpadding="0" '
        f'style="margin:8px 0; border:1px solid {border}; background-color:{bg};">'
        f'<tr><td style="background-color:{header_bg}; color:{header_fg}; '
        f'padding:3px 8px; font-size:10px; font-weight:bold;">{lang_label}</td></tr>'
        f'<tr><td style="padding:8px 10px;">'
        f'<pre style="margin:0; font-family:Monospace; font-size:12px; white-space:pre-wrap;">'
        f'{highlighted}</pre></td></tr></table>'
    )


def _format_inline(text: str, dark: bool) -> str:
    code_bg = "#1b1e20" if dark else "#eaecef"
    code_fg = "#3daee9" if dark else "#1b6ca8"

    # Protect inline code first
    inline_parts: List[str] = []

    def _stash_inline(m):
        idx = len(inline_parts)
        snippet = m.group(1)  # already escaped below
        inline_parts.append(
            f'<code style="background-color:{code_bg}; color:{code_fg}; '
            f'padding:1px 4px; font-family:Monospace;">{snippet}</code>'
        )
        return f"\x00INLINE{idx}\x00"

    escaped = html.escape(text)
    escaped = re.sub(r"`([^`]+)`", _stash_inline, escaped)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"\*(.+?)\*", r"<i>\1</i>", escaped)

    for idx, part in enumerate(inline_parts):
        escaped = escaped.replace(f"\x00INLINE{idx}\x00", part)
    return escaped


def render_markdown_html(markdown_text: str, dark: bool = True) -> str:
    """Convert Markdown text to clean HTML suitable for QTextBrowser."""
    if not markdown_text:
        return ""

    # Split out fenced code blocks
    code_blocks: List[str] = []

    def _stash_code(m):
        idx = len(code_blocks)
        lang = (m.group(1) or "").strip()
        code = m.group(2).rstrip("\n")
        code_blocks.append(_highlight_code(code, lang, dark))
        return f"\n\x00CODEBLOCK{idx}\x00\n"

    text = CODE_BLOCK_RE.sub(_stash_code, markdown_text)
    # Handle unclosed fenced code block during streaming
    unclosed = re.search(r"```([a-zA-Z0-9_+\-#.]*)\n(.*)$", text, re.DOTALL)
    if unclosed:
        idx = len(code_blocks)
        lang = (unclosed.group(1) or "").strip()
        code = unclosed.group(2)
        code_blocks.append(_highlight_code(code, lang, dark))
        text = text[: unclosed.start()] + f"\n\x00CODEBLOCK{idx}\x00\n"

    lines = text.splitlines()
    out: List[str] = []
    in_ul = False
    in_ol = False

    def _close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    quote_border = "#3daee9" if dark else "#1d99f3"
    quote_fg = "#bdc3c7" if dark else "#555a5e"

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("\x00CODEBLOCK") and stripped.endswith("\x00"):
            _close_lists()
            out.append(stripped)
            continue

        if not stripped:
            _close_lists()
            continue

        if stripped in ("---", "***", "___"):
            _close_lists()
            out.append("<hr/>")
            continue

        if stripped.startswith("### "):
            _close_lists()
            out.append(f"<h4>{_format_inline(stripped[4:], dark)}</h4>")
        elif stripped.startswith("## "):
            _close_lists()
            out.append(f"<h3>{_format_inline(stripped[3:], dark)}</h3>")
        elif stripped.startswith("# "):
            _close_lists()
            out.append(f"<h2>{_format_inline(stripped[2:], dark)}</h2>")
        elif stripped.startswith("> "):
            _close_lists()
            out.append(
                f'<blockquote style="border-left:3px solid {quote_border}; '
                f'margin:4px 0; padding-left:8px; color:{quote_fg};">'
                f'{_format_inline(stripped[2:], dark)}</blockquote>'
            )
        elif re.match(r"^[-*]\s+", stripped):
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul style='margin:4px 0;'>")
                in_ul = True
            item_txt = re.sub(r"^[-*]\s+", "", stripped)
            out.append(f"<li>{_format_inline(item_txt, dark)}</li>")
        elif re.match(r"^\d+\.\s+", stripped):
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol style='margin:4px 0;'>")
                in_ol = True
            item_txt = re.sub(r"^\d+\.\s+", "", stripped)
            out.append(f"<li>{_format_inline(item_txt, dark)}</li>")
        else:
            _close_lists()
            out.append(f"<p style='margin:4px 0;'>{_format_inline(stripped, dark)}</p>")

    _close_lists()
    result = "\n".join(out)
    for idx, block_html in enumerate(code_blocks):
        result = result.replace(f"\x00CODEBLOCK{idx}\x00", block_html)
    return result
