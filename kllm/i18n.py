# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Translations for KLLM.

English is the source language and the fallback. Translations live in
po/<lang>.po. install.sh compiles them to kllm/locale/<lang>/LC_MESSAGES/kllm.mo
with tools/i18n.py (pure Python, no gettext tools needed). When KLLM runs from
a source checkout without compiled catalogs, the .po file is read directly.

The language follows the system locale, with the same precedence as GNU
gettext: LANGUAGE (a colon-separated list), then LC_ALL, LC_MESSAGES and LANG.
"""
import ast
import gettext as _gettext
import os
import struct
from typing import Dict, Iterable, List, Mapping, Optional

DOMAIN = "kllm"
SOURCE_LANGUAGE = "en"
PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
LOCALE_DIR = os.path.join(PACKAGE_DIR, "locale")
PO_DIR = os.path.join(os.path.dirname(PACKAGE_DIR), "po")

_translation: _gettext.NullTranslations = _gettext.NullTranslations()
_language = SOURCE_LANGUAGE


def _(message: str) -> str:
    """Translate a user-visible string."""
    return _translation.gettext(message)


def N_(message: str) -> str:
    """Mark a string for translation without translating it yet."""
    return message


def current_language() -> str:
    return _language


# --------------------------------------------------------------------------
# .po parsing and .mo writing
# --------------------------------------------------------------------------

def parse_po(path: str) -> Dict[str, str]:
    """Read a .po file into {msgid: msgstr}. Fuzzy and empty entries are skipped.

    The header (msgid "") is kept. Plural entries use the gettext .mo layout:
    "singular\\0plural" -> "form0\\0form1".
    """
    catalog: Dict[str, str] = {}
    entry: Dict[str, object] = {}
    fuzzy = False
    section: Optional[str] = None

    def flush():
        nonlocal entry, fuzzy, section
        if "msgid" in entry and not fuzzy:
            msgid = entry["msgid"]
            if "msgctxt" in entry:
                msgid = f"{entry['msgctxt']}\x04{msgid}"
            if "msgid_plural" in entry:
                forms = entry.get("plurals", {})
                key = f"{msgid}\x00{entry['msgid_plural']}"
                values = [forms[i] for i in sorted(forms)]  # type: ignore[index]
                if values and all(values):
                    catalog[key] = "\x00".join(values)
            else:
                msgstr = entry.get("msgstr", "")
                if msgstr or msgid == "":
                    catalog[msgid] = msgstr  # type: ignore[assignment]
        entry = {}
        fuzzy = False
        section = None

    with open(path, "r", encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line:
                flush()
                continue
            if line.startswith("#"):
                if section in ("msgstr", "plural"):
                    flush()
                if line.startswith("#,") and "fuzzy" in line:
                    fuzzy = True
                continue
            keyword, _sep, rest = line.partition(" ")
            if line.startswith('"'):
                value = _unquote(line, path, lineno)
                if section is None:
                    raise ValueError(f"{path}:{lineno}: string without keyword")
                if section == "plural":
                    idx = entry["_plural_idx"]
                    entry["plurals"][idx] += value  # type: ignore[index]
                else:
                    entry[section] = entry.get(section, "") + value  # type: ignore[operator]
                continue
            if keyword in ("msgctxt", "msgid") and section in ("msgstr", "plural"):
                flush()
            value = _unquote(rest.strip(), path, lineno)
            if keyword in ("msgctxt", "msgid", "msgid_plural", "msgstr"):
                entry[keyword] = value
                section = keyword
            elif keyword.startswith("msgstr[") and keyword.endswith("]"):
                idx = int(keyword[7:-1])
                entry.setdefault("plurals", {})[idx] = value  # type: ignore[union-attr]
                entry["_plural_idx"] = idx
                section = "plural"
            else:
                raise ValueError(f"{path}:{lineno}: unknown keyword {keyword!r}")
    flush()
    return catalog


def _unquote(text: str, path: str, lineno: int) -> str:
    if len(text) < 2 or not (text.startswith('"') and text.endswith('"')):
        raise ValueError(f"{path}:{lineno}: expected a quoted string")
    return ast.literal_eval(text)


def write_mo(catalog: Mapping[str, str], path: str) -> None:
    """Write a GNU .mo file (same layout as CPython's Tools/i18n/msgfmt.py)."""
    keys = sorted(catalog)
    ids = b""
    strs = b""
    offsets = []
    for key in keys:
        k = key.encode("utf-8")
        v = catalog[key].encode("utf-8")
        offsets.append((len(ids), len(k), len(strs), len(v)))
        ids += k + b"\x00"
        strs += v + b"\x00"
    count = len(keys)
    keystart = 7 * 4 + 16 * count
    valuestart = keystart + len(ids)
    koffsets: List[int] = []
    voffsets: List[int] = []
    for o1, l1, o2, l2 in offsets:
        koffsets += [l1, o1 + keystart]
        voffsets += [l2, o2 + valuestart]
    header = struct.pack(
        "Iiiiiii",
        0x950412DE,  # magic
        0,  # version
        count,
        7 * 4,  # start of key index
        7 * 4 + count * 8,  # start of value index
        0,
        0,  # no hash table
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(header)
        fh.write(struct.pack(f"{len(koffsets)}i", *koffsets))
        fh.write(struct.pack(f"{len(voffsets)}i", *voffsets))
        fh.write(ids)
        fh.write(strs)


class _CatalogTranslations(_gettext.NullTranslations):
    """Translations backed by a parsed .po file (used when no .mo is installed)."""

    def __init__(self, catalog: Mapping[str, str]):
        super().__init__()
        self._catalog = dict(catalog)

    def gettext(self, message):
        return self._catalog.get(message) or message

    def ngettext(self, msgid1, msgid2, n):
        forms = self._catalog.get(f"{msgid1}\x00{msgid2}")
        if forms:
            parts = forms.split("\x00")
            return parts[0] if n == 1 or len(parts) == 1 else parts[1]
        return msgid1 if n == 1 else msgid2


# --------------------------------------------------------------------------
# Language detection and setup
# --------------------------------------------------------------------------

def available_languages() -> List[str]:
    langs = set()
    if os.path.isdir(LOCALE_DIR):
        for name in os.listdir(LOCALE_DIR):
            if os.path.isfile(os.path.join(LOCALE_DIR, name, "LC_MESSAGES", f"{DOMAIN}.mo")):
                langs.add(name)
    if os.path.isdir(PO_DIR):
        for name in os.listdir(PO_DIR):
            if name.endswith(".po"):
                langs.add(name[:-3])
    return sorted(langs)


def requested_languages(env: Optional[Mapping[str, str]] = None) -> List[str]:
    """Languages asked for by the environment, most preferred first.

    'pt_BR.UTF-8' becomes 'pt_BR'. An empty list means the C/POSIX locale.
    """
    env = os.environ if env is None else env
    locale_value = ""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if env.get(var):
            locale_value = env[var]
            break
    base = locale_value.split(".")[0].split("@")[0]
    if not base or base in ("C", "POSIX"):
        # GNU gettext ignores LANGUAGE when the locale is C.
        return []
    candidates = [p for p in env.get("LANGUAGE", "").split(":") if p]
    candidates.append(locale_value)
    result: List[str] = []
    for cand in candidates:
        code = cand.split(".")[0].split("@")[0]
        if code and code not in result and code not in ("C", "POSIX"):
            result.append(code)
    return result


def choose_language(requested: Iterable[str], available: Iterable[str]) -> str:
    """Pick the best available translation; English when nothing matches."""
    available = list(available)
    for code in requested:
        lang = code.split("_")[0]
        if lang == SOURCE_LANGUAGE:
            return SOURCE_LANGUAGE
        if code in available:
            return code
        # pt_PT or plain "pt": the closest translation of the same language.
        for avail in available:
            if avail.split("_")[0] == lang:
                return avail
    return SOURCE_LANGUAGE


def load_translations(language: str) -> _gettext.NullTranslations:
    if language == SOURCE_LANGUAGE:
        return _gettext.NullTranslations()
    mo_path = os.path.join(LOCALE_DIR, language, "LC_MESSAGES", f"{DOMAIN}.mo")
    if os.path.isfile(mo_path):
        with open(mo_path, "rb") as fh:
            return _gettext.GNUTranslations(fh)
    po_path = os.path.join(PO_DIR, f"{language}.po")
    if os.path.isfile(po_path):
        return _CatalogTranslations(parse_po(po_path))
    return _gettext.NullTranslations()


def setup(language: Optional[str] = None, env: Optional[Mapping[str, str]] = None) -> str:
    """Activate the translation for `language` (default: from the system locale)."""
    global _translation, _language
    if language is None:
        language = choose_language(requested_languages(env), available_languages())
    try:
        _translation = load_translations(language)
    except (OSError, ValueError):
        _translation = _gettext.NullTranslations()
        language = SOURCE_LANGUAGE
    _language = language
    return language
