# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Lightweight Markdown + Pygments code block renderer for Qt QTextBrowser.
"""
import html
import json
import re
from typing import List, Optional, Tuple

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name, guess_lexer
from pygments.util import ClassNotFound

from kllm.core import math_render
from kllm.core.plot_spec import PLOT_LANGUAGES, looks_like_scene
from kllm.i18n import _


# A fence opens at the start of a line (indentation allowed) and may carry a
# language tag plus extra words ("``python title=x"); it closes on its own line.
# Opening and closing fences use three backticks. The closing fence must be at
# least three and may appear with trailing whitespace, but must not be confused
# with the three backticks embedded in a code line.
_FENCE_OPEN = r"^(?P<indent>[ \t]*)```[ \t]*(?P<lang>[\w+\-#.]*)[^\n]*\n"
CODE_BLOCK_RE = re.compile(
    _FENCE_OPEN + r"(?P<code>.*?)^[ \t]*```[ \t]*$",
    re.DOTALL | re.MULTILINE,
)
UNCLOSED_BLOCK_RE = re.compile(_FENCE_OPEN + r"(?P<code>.*)\Z", re.DOTALL | re.MULTILINE)

# Lexers that Pygments' own guess may return; anything else it guesses for a
# short snippet is usually wrong (Python read as "Tera Term macro", and so on).
_TRUSTED_GUESSES = {"c", "cpp", "xml", "html", "css", "php", "rust", "go", "yaml", "toml", "ini", "diff", "dockerfile"}

_SHELL_CMD = re.compile(
    r"^\s*(?:\$ |sudo |#!/(?:usr/)?bin/(?:env )?(?:ba|z)?sh|(?:ls|cd|pwd|cat|echo|mkdir|rm|cp|mv|chmod|chown|grep|find|curl|wget|"
    r"git|pip3?|npm|npx|yarn|pacman|yay|paru|apt(?:-get)?|dnf|zypper|flatpak|systemctl|journalctl|docker|podman|"
    r"export|source|make|cmake|ollama|python3?|tar|ssh|scp)\b)",
    re.MULTILINE,
)


def _normalize(text: str) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def _dedent(code: str, indent: str) -> str:
    """Remove the fence's own indentation from each code line."""
    if not indent:
        return code
    return "\n".join(line[len(indent):] if line.startswith(indent) else line.lstrip(" \t") for line in code.split("\n"))


def _block_code(match: "re.Match[str]") -> str:
    return _dedent(match.group("code"), match.group("indent")).rstrip("\n")


def extract_code_blocks(markdown_text: str) -> List[Tuple[str, str]]:
    """Return list of (language, code) tuples from fenced code blocks."""
    blocks = []
    for match in CODE_BLOCK_RE.finditer(_normalize(markdown_text)):
        lang = (match.group("lang") or "text").strip()
        blocks.append((lang, _block_code(match)))
    return blocks


def split_plot_blocks(markdown_text: str) -> List[Tuple[str, str]]:
    """
    The answer cut around closed `plot` blocks: [("text", markdown), ("plot", code), ...]. A plot block that is still
    being written (no closing fence yet) stays in the text and shows as code until it is complete.
    """
    text = _normalize(markdown_text)
    parts: List[Tuple[str, str]] = []
    last = 0
    for match in CODE_BLOCK_RE.finditer(text):
        if (match.group("lang") or "").strip().lower() not in PLOT_LANGUAGES and not looks_like_scene(_block_code(match)):
            continue
        before = text[last:match.start()]
        if before.strip():
            parts.append(("text", before))
        parts.append(("plot", _block_code(match)))
        last = match.end()
    rest = text[last:]
    if rest.strip() or not parts:
        parts.append(("text", rest))
    return parts


def guess_language(code: str) -> Optional[str]:
    """Best-effort language for an untagged code block, or None for plain text."""
    s = code.strip()
    if not s:
        return None
    if s[0] in "{[":
        try:
            json.loads(s)
            return "json"
        except ValueError:
            pass
    if re.match(r"<(?:!DOCTYPE|html|head|body|div|span|p|a|ul|li|table|form|script|style)\b", s, re.I):
        return "html"
    if re.match(r"(?:SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|WITH|TRUNCATE|GRANT)\b", s, re.I):
        return "sql"
    if re.search(r"\b(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?(?:class|void|interface|record)\b|System\.out\.", s):
        return "java"
    if re.search(r"^\s*#include\s*[<\"]", s, re.M):
        return "cpp" if re.search(r"std::|iostream|\bclass\b|template\s*<", s) else "c"
    if re.search(r"^\s*(?:def \w+\(|class \w+.*:\s*$|import \w+|from [\w.]+ import |if __name__ ==|print\()", s, re.M):
        return "python"
    if re.search(r"\b(?:const|let|var)\s+\w+\s*=|\bfunction\s*\w*\s*\(|=>|console\.log|document\.|require\(", s):
        return "javascript"
    if _SHELL_CMD.search(s):
        return "bash"
    try:
        lexer = guess_lexer(s)
    except ClassNotFound:
        return None
    alias = lexer.aliases[0] if lexer.aliases else ""
    return alias if alias in _TRUSTED_GUESSES else None


def _lexer_for(code: str, lang: str):
    """Lexer and label for a block: the tagged language, else a guess, else plain text."""
    if lang:
        try:
            return get_lexer_by_name(lang, stripall=False), lang
        except ClassNotFound:
            pass
    guessed = guess_language(code)
    if guessed:
        try:
            return get_lexer_by_name(guessed, stripall=False), lang or guessed
        except ClassNotFound:
            pass
    return TextLexer(), lang


def _highlight_code(code: str, lang: str, dark: bool) -> str:
    lexer, label = _lexer_for(code, lang)

    style_name = "monokai" if dark else "friendly"
    bg = "#1b1e20" if dark else "#f4f5f6"
    border = "#3daee9" if dark else "#bdc3c7"
    header_bg = "#232629" if dark else "#e3e6e8"
    header_fg = "#95a5a6" if dark else "#555a5e"
    # Tokens the style leaves uncolored would otherwise take the palette's text
    # color, which can be dark on the dark block background.
    code_fg = "#f8f8f2" if dark else "#232627"

    formatter = HtmlFormatter(
        noclasses=True,
        nowrap=True,
        style=style_name,
    )
    highlighted = highlight(code, lexer, formatter).rstrip("\n")
    lang_label = html.escape(label.upper() if label else _("Code").upper())
    return (
        f'<table width="100%" cellspacing="0" cellpadding="0" '
        f'style="margin:8px 0; border:1px solid {border}; background-color:{bg};">'
        f'<tr><td style="background-color:{header_bg}; color:{header_fg}; '
        f'padding:3px 8px; font-size:10px; font-weight:bold;">{lang_label}</td></tr>'
        f'<tr><td style="padding:8px 10px;">'
        f'<pre style="margin:0; color:{code_fg}; font-family:Monospace; font-size:12px; white-space:pre-wrap;">'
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
        lang = (m.group("lang") or "").strip()
        code_blocks.append(_highlight_code(_block_code(m), lang, dark))
        return f"\n\x00CODEBLOCK{idx}\x00\n"

    text = CODE_BLOCK_RE.sub(_stash_code, _normalize(markdown_text))
    # Handle unclosed fenced code block during streaming
    unclosed = UNCLOSED_BLOCK_RE.search(text)
    if unclosed:
        idx = len(code_blocks)
        lang = (unclosed.group("lang") or "").strip()
        code_blocks.append(_highlight_code(_dedent(unclosed.group("code"), unclosed.group("indent")), lang, dark))
        text = text[: unclosed.start()] + f"\n\x00CODEBLOCK{idx}\x00\n"

    # Formulas: drawn as images (or readable text) and kept out of the bold/italic rules; inline code stays as written
    formulas: List[str] = []

    def _stash_math(m):
        if m.group("code"):
            return m.group("code")
        display = m.group("display") is not None or m.group("display2") is not None
        latex = next(g for g in (m.group("inline"), m.group("display"), m.group("display2"), m.group("inline2")) if g is not None)
        formulas.append(math_render.formula_html(latex, display, dark))
        mark = f"\x00MATH{len(formulas) - 1}\x00"
        return f"\n{mark}\n" if display else mark

    if math_render.has_math(text):
        text = math_render.MATH_RE.sub(_stash_math, text)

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

        if re.fullmatch(r"\x00MATH\d+\x00", stripped):
            _close_lists()
            out.append(f"<p align='center' style='margin:6px 0;'>{stripped}</p>")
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
    for idx, formula in enumerate(formulas):
        result = result.replace(f"\x00MATH{idx}\x00", formula)
    return result
