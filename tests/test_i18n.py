# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
import gettext
import importlib.util
import os
import re
import string
import tempfile
import unittest
import xml.etree.ElementTree as ET
from configparser import ConfigParser
from unittest import mock

from kllm import APP_ID, i18n

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PO_PT = os.path.join(ROOT, "po", "pt_BR.po")


def _load_tool():
    spec = importlib.util.spec_from_file_location("kllm_i18n_tool", os.path.join(ROOT, "tools", "i18n.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool()


def _fields(text):
    return sorted({f for _lit, f, _spec, _conv in string.Formatter().parse(text) if f is not None})


class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.messages, self.problems = TOOL.extract()
        self.catalog = i18n.parse_po(PO_PT)

    def test_source_strings_are_extractable(self):
        self.assertEqual(self.problems, [])
        self.assertGreater(len(self.messages), 80)

    def test_pt_br_covers_every_string(self):
        missing = [m for m in self.messages if not self.catalog.get(m)]
        self.assertEqual(missing, [], "untranslated strings in po/pt_BR.po")

    def test_no_stale_translations(self):
        stale = [m for m in self.catalog if m and m not in self.messages]
        self.assertEqual(stale, [], "run: python3 tools/i18n.py update")

    def test_placeholders_and_accelerators_match(self):
        for msgid in self.messages:
            msgstr = self.catalog[msgid]
            self.assertEqual(_fields(msgid), _fields(msgstr), msgid)
            self.assertEqual(msgid.count("&") > 0, msgstr.count("&") > 0, msgid)
            self.assertEqual(msgid.count("\n"), msgstr.count("\n"), msgid)

    def test_template_is_up_to_date(self):
        pot = i18n.parse_po(os.path.join(ROOT, "po", "kllm.pot"))
        # The template has empty msgstr, so parse_po keeps only the header; compare ids instead.
        with open(os.path.join(ROOT, "po", "kllm.pot"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("", pot)
        self.assertEqual(text.count("\nmsgid "), len(self.messages) + 1, "run: python3 tools/i18n.py extract")

    def test_sources_have_no_portuguese_left(self):
        accented = re.compile(r"[áàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ]")
        for path in TOOL.source_files():
            with open(path, encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, 1):
                    self.assertIsNone(accented.search(line), f"{path}:{lineno}: {line.strip()}")


class CatalogFormatTest(unittest.TestCase):
    def test_compiled_mo_matches_po(self):
        catalog = i18n.parse_po(PO_PT)
        with tempfile.TemporaryDirectory() as tmp:
            mo = os.path.join(tmp, "kllm.mo")
            i18n.write_mo(catalog, mo)
            with open(mo, "rb") as fh:
                trans = gettext.GNUTranslations(fh)
        self.assertEqual(trans.gettext("&File"), "&Arquivo")
        self.assertEqual(trans.gettext("Not in catalog"), "Not in catalog")
        for msgid, msgstr in catalog.items():
            if msgid:
                self.assertEqual(trans.gettext(msgid), msgstr)

    def test_parse_po_handles_multiline_fuzzy_and_plurals(self):
        po = (
            'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
            '#, fuzzy\nmsgid "Skip me"\nmsgstr "Pulado"\n\n'
            'msgid ""\n"Line one\\n"\n"Line two"\nmsgstr ""\n"Linha um\\n"\n"Linha dois"\n\n'
            'msgid "Empty"\nmsgstr ""\n\n'
            'msgid "{n} file"\nmsgid_plural "{n} files"\nmsgstr[0] "{n} arquivo"\nmsgstr[1] "{n} arquivos"\n'
        )
        with tempfile.NamedTemporaryFile("w", suffix=".po", delete=False, encoding="utf-8") as fh:
            fh.write(po)
        self.addCleanup(os.unlink, fh.name)
        catalog = i18n.parse_po(fh.name)
        self.assertNotIn("Skip me", catalog)
        self.assertNotIn("Empty", catalog)
        self.assertEqual(catalog["Line one\nLine two"], "Linha um\nLinha dois")
        self.assertEqual(catalog["{n} file\x00{n} files"], "{n} arquivo\x00{n} arquivos")


class LanguageDetectionTest(unittest.TestCase):
    AVAILABLE = ["pt_BR"]

    def pick(self, **env):
        return i18n.choose_language(i18n.requested_languages(env), self.AVAILABLE)

    def test_detection(self):
        self.assertEqual(self.pick(LANG="pt_BR.UTF-8"), "pt_BR")
        self.assertEqual(self.pick(LANG="en_US.UTF-8"), "en")
        self.assertEqual(self.pick(LANG="de_DE.UTF-8"), "en")
        self.assertEqual(self.pick(LANG="C"), "en")
        self.assertEqual(self.pick(), "en")
        self.assertEqual(self.pick(LANG="pt_PT.UTF-8"), "pt_BR")
        self.assertEqual(self.pick(LANG="en_US.UTF-8", LC_MESSAGES="pt_BR.UTF-8"), "pt_BR")
        self.assertEqual(self.pick(LANG="pt_BR.UTF-8", LC_ALL="en_US.UTF-8"), "en")
        self.assertEqual(self.pick(LANG="pt_BR.UTF-8", LANGUAGE="en_US:pt_BR"), "en")
        self.assertEqual(self.pick(LANG="en_US.UTF-8", LANGUAGE="pt_BR:en"), "pt_BR")
        self.assertEqual(self.pick(LANG="C", LANGUAGE="pt_BR"), "en")

    def test_setup_reads_po_when_nothing_is_compiled(self):
        with tempfile.TemporaryDirectory() as empty, mock.patch.object(i18n, "LOCALE_DIR", empty):
            try:
                self.assertEqual(i18n.setup(env={"LANG": "pt_BR.UTF-8"}), "pt_BR")
                self.assertEqual(i18n._("&Quit"), "&Sair")
                from kllm.core.models import Conversation

                self.assertEqual(Conversation().title, "Nova Conversa")
                self.assertEqual(i18n.setup(env={"LANG": "en_US.UTF-8"}), "en")
                self.assertEqual(i18n._("&Quit"), "&Quit")
                self.assertEqual(Conversation().title, "New Chat")
            finally:
                i18n.setup(language="en")


class DesktopMetadataTest(unittest.TestCase):
    def test_desktop_entry_is_translated(self):
        parser = ConfigParser(interpolation=None, strict=True)
        parser.optionxform = str
        parser.read(os.path.join(ROOT, "data", f"{APP_ID}.desktop"), encoding="utf-8")
        entry = parser["Desktop Entry"]
        for key in ("Name", "GenericName", "Comment", "Keywords"):
            self.assertTrue(entry.get(key), key)
            self.assertTrue(entry.get(f"{key}[pt_BR]"), f"{key}[pt_BR]")
        self.assertEqual(entry["Icon"], APP_ID)

    def test_metainfo_is_translated(self):
        tree = ET.parse(os.path.join(ROOT, "data", f"{APP_ID}.metainfo.xml"))
        lang = "{http://www.w3.org/XML/1998/namespace}lang"
        root = tree.getroot()
        self.assertEqual(root.findtext("id"), APP_ID)
        for parent, tag in ((root, "summary"), (root.find("description"), "p")):
            items = parent.findall(tag)
            english = [e for e in items if lang not in e.attrib]
            portuguese = [e for e in items if e.attrib.get(lang) == "pt-BR"]
            self.assertTrue(english, tag)
            self.assertEqual(len(english), len(portuguese), tag)


if __name__ == "__main__":
    unittest.main()
