#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Translation helper for KLLM (pure Python, no gettext tools needed).

  python3 tools/i18n.py extract   # write po/kllm.pot from _() / N_() calls
  python3 tools/i18n.py update    # add new strings to every po/<lang>.po
  python3 tools/i18n.py compile [DIR]  # po/<lang>.po -> DIR/<lang>/LC_MESSAGES/kllm.mo
                                       # (DIR defaults to kllm/locale)
  python3 tools/i18n.py check     # fail if any language misses a string
"""
import ast
import os
import sys
from typing import Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kllm import __version__  # noqa: E402
from kllm.i18n import DOMAIN, LOCALE_DIR, PO_DIR, parse_po, write_mo  # noqa: E402

SOURCE_DIRS = ["kllm"]
MARKERS = {"_", "N_"}

Location = Tuple[str, int]


def source_files() -> List[str]:
    files = []
    for top in SOURCE_DIRS:
        for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, top)):
            dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", "locale"))
            files += [os.path.join(dirpath, f) for f in sorted(filenames) if f.endswith(".py")]
    return files


def extract(files: List[str] = None) -> Tuple[Dict[str, List[Location]], List[str]]:
    """Return ({msgid: [(file, line)]}, [problems]) for every _("...") / N_("...") call."""
    messages: Dict[str, List[Location]] = {}
    problems: List[str] = []
    for path in files or source_files():
        rel = os.path.relpath(path, ROOT)
        with open(path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "_" and isinstance(node.ctx, ast.Store):
                problems.append(f"{rel}:{node.lineno}: '_' is assigned, which hides the translation function")
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in MARKERS):
                continue
            args = node.args
            if len(args) != 1 or node.keywords:
                problems.append(f"{rel}:{node.lineno}: {node.func.id}() takes exactly one argument")
                continue
            if node.func.id == "_" and isinstance(args[0], (ast.Name, ast.Attribute, ast.Subscript)):
                continue  # translating a string marked elsewhere with N_()
            if not (isinstance(args[0], ast.Constant) and isinstance(args[0].value, str)):
                problems.append(
                    f"{rel}:{node.lineno}: {node.func.id}() needs a plain string literal "
                    "(use .format() on the result, not an f-string inside)"
                )
                continue
            msgid = args[0].value
            if not msgid:
                problems.append(f"{rel}:{node.lineno}: empty string marked for translation")
                continue
            messages.setdefault(msgid, []).append((rel, node.lineno))
    return messages, problems


def _quote(text: str) -> str:
    out = text.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t")
    if "\n" not in out:
        return f'"{out}"'
    parts = out.split("\n")
    lines = [p + "\\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])
    return '""\n' + "\n".join(f'"{line}"' for line in lines)


def _header(language: str = "") -> str:
    lang_line = f'"Language: {language}\\n"\n' if language else '"Language: \\n"\n'
    plural = '"Plural-Forms: nplurals=2; plural=(n > 1);\\n"\n' if language.startswith("pt") else ""
    return (
        'msgid ""\nmsgstr ""\n'
        f'"Project-Id-Version: KLLM {__version__}\\n"\n'
        '"Report-Msgid-Bugs-To: https://github.com/MarleyS439/kllm/issues\\n"\n'
        f"{lang_line}"
        '"MIME-Version: 1.0\\n"\n'
        '"Content-Type: text/plain; charset=UTF-8\\n"\n'
        '"Content-Transfer-Encoding: 8bit\\n"\n'
        f"{plural}"
    )


def _entries(messages: Dict[str, List[Location]], translations: Dict[str, str]) -> str:
    chunks = []
    for msgid in sorted(messages, key=lambda m: messages[m][0]):
        refs = " ".join(f"{f}:{line}" for f, line in messages[msgid])
        flags = "#, python-brace-format\n" if "{" in msgid else ""
        chunks.append(
            f"#: {refs}\n{flags}msgid {_quote(msgid)}\nmsgstr {_quote(translations.get(msgid, ''))}\n"
        )
    return "\n".join(chunks)


def cmd_extract() -> int:
    messages, problems = extract()
    for p in problems:
        print(p, file=sys.stderr)
    os.makedirs(PO_DIR, exist_ok=True)
    pot = os.path.join(PO_DIR, f"{DOMAIN}.pot")
    with open(pot, "w", encoding="utf-8") as fh:
        fh.write("# KLLM translation template.\n# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary\n")
        fh.write(_header() + "\n" + _entries(messages, {}))
    print(f"{pot}: {len(messages)} strings")
    return 1 if problems else 0


def po_files() -> List[str]:
    return sorted(os.path.join(PO_DIR, f) for f in os.listdir(PO_DIR) if f.endswith(".po"))


def cmd_update() -> int:
    status = cmd_extract()
    messages, _problems = extract()
    for po in po_files():
        language = os.path.basename(po)[:-3]
        old = parse_po(po)
        with open(po, "w", encoding="utf-8") as fh:
            fh.write(f"# KLLM translation: {language}.\n# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary\n")
            fh.write(_header(language) + "\n" + _entries(messages, old))
        missing = [m for m in messages if not old.get(m)]
        print(f"{po}: {len(messages) - len(missing)}/{len(messages)} translated")
    return status


def cmd_compile(out_dir: str = LOCALE_DIR) -> int:
    for po in po_files():
        language = os.path.basename(po)[:-3]
        mo = os.path.join(out_dir, language, "LC_MESSAGES", f"{DOMAIN}.mo")
        catalog = parse_po(po)
        write_mo(catalog, mo)
        print(f"{mo}: {len([k for k in catalog if k])} strings")
    return 0


def missing_translations() -> Dict[str, List[str]]:
    messages, _problems = extract()
    result = {}
    for po in po_files():
        catalog = parse_po(po)
        result[os.path.basename(po)[:-3]] = sorted(m for m in messages if not catalog.get(m))
    return result


def cmd_check() -> int:
    _messages, problems = extract()
    status = 0
    for p in problems:
        print(p, file=sys.stderr)
        status = 1
    for language, missing in missing_translations().items():
        for m in missing:
            print(f"{language}: missing translation: {m!r}", file=sys.stderr)
        status = status or (1 if missing else 0)
    print("ok" if status == 0 else "translations incomplete")
    return status


def main(argv: List[str]) -> int:
    commands = {"extract": cmd_extract, "update": cmd_update, "compile": cmd_compile, "check": cmd_check}
    if argv[:1] == ["compile"] and len(argv) == 2:
        return cmd_compile(os.path.abspath(argv[1]))
    if len(argv) != 1 or argv[0] not in commands:
        print(__doc__.strip())
        return 2
    return commands[argv[0]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
