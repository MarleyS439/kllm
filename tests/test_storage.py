# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
import json
import os
import stat
import tempfile
import unittest
from unittest import mock

from kllm.core import storage
from kllm.core.models import ChatMessage, Conversation, match_preset, preset_prompt


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = os.path.join(self.tmp.name, "data")
        self.config = os.path.join(self.tmp.name, "config")
        env = {"XDG_DATA_HOME": self.data, "XDG_CONFIG_HOME": self.config, "HOME": self.tmp.name}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_paths_follow_xdg(self):
        self.assertEqual(storage.conversations_file(), os.path.join(self.data, "kllm", "conversations.json"))
        self.assertEqual(storage.settings_file(), os.path.join(self.config, "kllm", "settings.json"))

    def test_relative_xdg_values_are_ignored(self):
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": "relative/dir"}):
            self.assertEqual(
                storage.data_dir(), os.path.join(self.tmp.name, ".local", "share", "kllm")
            )

    def test_missing_file_gives_one_empty_conversation(self):
        convs = storage.StorageManager.load_conversations()
        self.assertEqual(len(convs), 1)
        self.assertEqual(convs[0].messages, [])

    def test_conversations_round_trip_and_private_mode(self):
        conv = Conversation(title="Sample", model="qwen2.5:3b-instruct")
        conv.messages.append(ChatMessage(role="user", content="Hello"))
        conv.messages.append(ChatMessage(role="assistant", content="Hi!", tokens_per_sec=12.5, eval_count=3))
        storage.StorageManager.save_conversations([conv])

        path = storage.conversations_file()
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        loaded = storage.StorageManager.load_conversations()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].id, conv.id)
        self.assertEqual(loaded[0].title, "Sample")
        self.assertEqual([m.content for m in loaded[0].messages], ["Hello", "Hi!"])
        self.assertEqual(loaded[0].messages[1].tokens_per_sec, 12.5)
        # No temporary files left behind by the atomic write.
        self.assertEqual(os.listdir(os.path.dirname(path)), ["conversations.json"])

    def test_damaged_file_is_kept_aside(self):
        path = storage.conversations_file()
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        convs = storage.StorageManager.load_conversations()
        self.assertEqual(len(convs), 1)
        self.assertTrue(os.path.exists(path + ".broken"))

    def test_settings_defaults_and_merge(self):
        settings = storage.StorageManager.load_settings()
        self.assertEqual(settings["ollama_url"], "http://localhost:11434")
        self.assertEqual(settings["sidebar_width"], 240)
        settings["ollama_url"] = "http://127.0.0.1:11434"
        settings["sidebar_width"] = 320
        storage.StorageManager.save_settings(settings)
        again = storage.StorageManager.load_settings()
        self.assertEqual(again["ollama_url"], "http://127.0.0.1:11434")
        self.assertEqual(again["sidebar_width"], 320)
        self.assertEqual(again["llamafile_port"], 8080)

    def test_legacy_settings_are_migrated(self):
        legacy = os.path.join(self.data, "kllm", "settings.json")
        os.makedirs(os.path.dirname(legacy))
        with open(legacy, "w", encoding="utf-8") as fh:
            json.dump({"llamafile_port": 9090}, fh)
        settings = storage.StorageManager.load_settings()
        self.assertEqual(settings["llamafile_port"], 9090)
        storage.StorageManager.save_settings(settings)
        self.assertTrue(os.path.exists(storage.settings_file()))
        self.assertFalse(os.path.exists(legacy))

    def test_from_dict_tolerates_missing_fields(self):
        conv = Conversation.from_dict({"messages": [{"content": "x"}, "junk"]})
        self.assertTrue(conv.id)
        self.assertEqual(len(conv.messages), 1)
        self.assertEqual(conv.messages[0].role, "user")

    def test_presets_match_their_prompt(self):
        self.assertEqual(match_preset(preset_prompt("code")), "code")
        self.assertIsNone(match_preset("something custom"))


if __name__ == "__main__":
    unittest.main()
