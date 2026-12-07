# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
LaTeX formulas in answers, drawn for QTextBrowser (which cannot typeset LaTeX by itself).

Models write \\( \\frac{a}{b} \\), \\[ \\int_0^1 x^2\\,dx \\] or $$ ... $$. When matplotlib is installed (it is optional),
its mathtext engine draws each formula as a crisp image in the text color, cached by formula. Without it, or for
LaTeX mathtext does not know (matrices), the formula becomes readable Unicode text: a/(b − 3), √90, x², ∫₀¹.
"""
import hashlib
import html
import io
import re
import struct
from typing import Dict, Optional, Tuple

SCHEME = "kllm-math"
# key -> (png bytes, logical width, logical height)
_IMAGES: Dict[str, Tuple[bytes, int, int]] = {}
_FAILED: set = set()
_SCALE = 2  # rendered at twice the size, shown at half: sharp on HiDPI screens
MAX_CACHE = 400

# Inline code is matched first and left alone; then \( \), \[ \], $$ $$ and $ $ (the last only when the content looks
# like a formula, so prices such as "$10 and $20" stay text)
MATH_RE = re.compile(
    r"(?P<code>`[^`\n]+`)|\\\((?P<inline>.+?)\\\)|\\\[(?P<display>.+?)\\\]|\$\$(?P<display2>.+?)\$\$"
    r"|(?<![\w$\\])\$(?=[^\s$])(?P<inline2>[^$\n]*?\\[a-zA-Z][^$\n]*?|[^$\n]*?[_^{}][^$\n]*?)(?<!\s)\$(?!\w)",
    re.DOTALL,
)


def has_math(text: str) -> bool:
    return bool(re.search(r"\\[(\[]|\$", text))


# ---- images (matplotlib, optional)

def _mathtext():
    try:
        from matplotlib import mathtext
        from matplotlib.font_manager import FontProperties
    except Exception:  # noqa: BLE001 - any import problem means "no images"
        return None
    return mathtext, FontProperties


def matplotlib_available() -> bool:
    return _mathtext() is not None


def _clean(latex: str) -> str:
    """LaTeX that mathtext does not know but can live without."""
    latex = re.sub(r"\\(?:displaystyle|textstyle|limits|nonumber|notag)\b", "", latex)
    latex = re.sub(r"\\tag\{[^}]*\}", "", latex)
    latex = re.sub(r"\\(?:dfrac|tfrac)\b", r"\\frac", latex)
    latex = latex.replace("\\operatorname", "\\mathrm").replace("\\le ", "\\leq ").replace("\\ge ", "\\geq ")
    return " ".join(latex.split())


def _rows(latex: str) -> list:
    """Rows of aligned/align/gather/cases environments, drawn one under the other."""
    match = re.fullmatch(r"\s*\\begin\{(aligned|align\*?|gathered|gather\*?|split|eqnarray\*?)\}(.*)\\end\{\1\}\s*", latex, re.S)
    if not match:
        return [latex]
    return [row.replace("&", "") for row in re.split(r"\\\\", match.group(2)) if row.strip()]


def _draw(mathtext, prop, latex: str, color: str, dpi: int):
    """PNG of the formula with a transparent background (math_to_image paints it white)."""
    from matplotlib.figure import Figure

    width, height, depth = mathtext.MathTextParser("path").parse(latex, dpi=72, prop=prop)[:3]
    fig = Figure(figsize=(width / 72.0, height / 72.0))
    fig.text(0, depth / height, latex, fontproperties=prop, color=color)
    buffer = io.BytesIO()
    fig.savefig(buffer, dpi=dpi, format="png", transparent=True)
    return buffer.getvalue()


def _png_size(data: bytes) -> Tuple[int, int]:
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def render_image(latex: str, color: str, size_pt: float) -> Optional[str]:
    """Draw the formula and return its cache key, or None when it cannot be drawn."""
    key = hashlib.sha1(f"{latex}|{color}|{size_pt}".encode()).hexdigest()[:20]
    if key in _IMAGES:
        return key
    if key in _FAILED:
        return None
    engine = _mathtext()
    if not engine:
        return None
    mathtext, font = engine
    try:
        data = _draw(mathtext, font(size=size_pt), f"${_clean(latex)}$", color, 96 * _SCALE)
    except Exception:  # noqa: BLE001 - mathtext raises ValueError and parser errors for unknown LaTeX
        _FAILED.add(key)
        return None
    width, height = _png_size(data)
    if len(_IMAGES) >= MAX_CACHE:
        _IMAGES.pop(next(iter(_IMAGES)))
    _IMAGES[key] = (data, max(1, width // _SCALE), max(1, height // _SCALE))
    return key


def image_data(key: str) -> Optional[bytes]:
    found = _IMAGES.get(key)
    return found[0] if found else None


# ---- Unicode fallback

_SYMBOLS = {
    "cdot": "·", "times": "×", "div": "÷", "pm": "±", "mp": "∓", "approx": "≈", "neq": "≠", "ne": "≠", "leq": "≤",
    "le": "≤", "geq": "≥", "ge": "≥", "infty": "∞", "to": "→", "rightarrow": "→", "leftarrow": "←", "Rightarrow": "⇒",
    "implies": "⇒", "Leftrightarrow": "⇔", "iff": "⇔", "sum": "∑", "prod": "∏", "int": "∫", "oint": "∮", "partial": "∂",
    "nabla": "∇", "in": "∈", "notin": "∉", "subset": "⊂", "subseteq": "⊆", "cup": "∪", "cap": "∩", "forall": "∀",
    "exists": "∃", "degree": "°", "circ": "°", "ldots": "…", "cdots": "⋯", "dots": "…", "equiv": "≡", "propto": "∝",
    "angle": "∠", "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ",
    "varphi": "φ", "omega": "ω", "Delta": "Δ", "Sigma": "Σ", "Omega": "Ω", "Pi": "Π", "Gamma": "Γ", "Theta": "Θ",
    "Lambda": "Λ", "Phi": "Φ", "quad": " ", "qquad": "  ", "lim": "lim", "sin": "sin", "cos": "cos", "tan": "tan",
    "log": "log", "ln": "ln", "exp": "exp", "max": "max", "min": "min",
}
_SUPER = str.maketrans("0123456789+-=()niax", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵃˣ")
_SUB = str.maketrans("0123456789+-=()aeiox", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑᵢₒₓ")
_SUPER_CHARS = set("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵃˣ")
_SUB_CHARS = set("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑᵢₒₓ")
_WRAPPERS = ("text", "mathrm", "mathbf", "mathit", "textbf", "textit", "operatorname", "mbox", "boxed", "mathbb", "mathcal")
_SKIPPED = ("left", "right", "big", "Big", "bigl", "bigr", "Bigl", "Bigr", "displaystyle", "textstyle", "limits")


def _group(text: str, start: int) -> Tuple[str, int]:
    if start >= len(text):
        return "", start
    if text[start] != "{":
        return text[start], start + 1
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:index], index + 1
    return text[start + 1:], len(text)


def _skip(text: str, index: int) -> int:
    while index < len(text) and text[index] == " ":
        index += 1
    return index


def _wrap(part: str) -> str:
    part = part.strip()
    return part if re.fullmatch(r"[\w.,·√²³π]+|\(.*\)", part) else f"({part})"


def _script(text: str, table, chars: set, mark: str) -> str:
    mapped = text.translate(table)
    return mapped if all(c in chars for c in mapped) else f"{mark}{_wrap(text)}"


def to_unicode(formula: str) -> str:
    out, index = [], 0
    formula = re.sub(r"\\begin\{\w+\*?\}|\\end\{\w+\*?\}", "", formula).replace("&", "")
    while index < len(formula):
        char = formula[index]
        if char == "\\":
            match = re.match(r"\\([a-zA-Z]+|.)", formula[index:])
            name = match.group(1)
            index += len(match.group(0))
            if name in ("frac", "dfrac", "tfrac"):
                top, index = _group(formula, _skip(formula, index))
                bottom, index = _group(formula, _skip(formula, index))
                out.append(f"{_wrap(to_unicode(top))}/{_wrap(to_unicode(bottom))}")
            elif name == "sqrt":
                root = ""
                if index < len(formula) and formula[index] == "[":
                    end = formula.find("]", index)
                    root, index = formula[index + 1:end], end + 1
                inner, index = _group(formula, _skip(formula, index))
                out.append(f"{root.translate(_SUPER)}√{_wrap(to_unicode(inner))}")
            elif name in ("int", "sum", "prod", "oint") and index < len(formula) and formula[index] in "_^":
                limits = {}
                while index < len(formula) and formula[index] in "_^" and formula[index] not in limits:
                    mark = formula[index]
                    limits[mark], index = _group(formula, index + 1)
                low, high = to_unicode(limits.get("_", "")), to_unicode(limits.get("^", ""))
                low_m, high_m = low.translate(_SUB), high.translate(_SUPER)
                if all(c in _SUB_CHARS for c in low_m) and all(c in _SUPER_CHARS for c in high_m):
                    out.append(f"{_SYMBOLS[name]}{low_m}{high_m}")
                else:
                    out.append(f"{_SYMBOLS[name]}[{low}, {high}]" if high else f"{_SYMBOLS[name]}[{low}]")
            elif name in _WRAPPERS:
                inner, index = _group(formula, _skip(formula, index))
                out.append(to_unicode(inner))
            elif name in _SKIPPED:
                continue
            elif name in (",", ";", ":", " "):
                out.append(" ")
            elif name == "!":
                continue
            elif name in ("{", "}", "$", "&", "#", "_", "%"):
                out.append(name)
            elif name == "\\":
                out.append("; ")
            else:
                out.append(_SYMBOLS.get(name, name))
        elif char in "^_":
            inner, index = _group(formula, index + 1)
            converted = to_unicode(inner)
            out.append(_script(converted, _SUPER, _SUPER_CHARS, "^") if char == "^" else _script(converted, _SUB, _SUB_CHARS, "_"))
        elif char in "{}":
            index += 1
        else:
            out.append("−" if char == "-" and out and out[-1].endswith(" ") else char)
            index += 1
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()


# ---- HTML

def formula_html(latex: str, display: bool, dark: bool) -> str:
    """HTML for one formula: an image when it can be drawn, readable text otherwise."""
    color = "#eff0f1" if dark else "#232629"
    rows = _rows(latex.strip()) if display else [latex.strip()]
    pieces = []
    for row in rows:
        key = render_image(row, color, 13.0 if display else 11.0)
        if key:
            _data, width, height = _IMAGES[key]
            pieces.append(f'<img src="{SCHEME}:{key}" width="{width}" height="{height}" align="middle" alt="{html.escape(row, quote=True)}">')
        else:
            pieces.append(f"<span style=\"font-family:'DejaVu Serif',serif;\">{html.escape(to_unicode(row))}</span>")
    return "<br>".join(pieces)
