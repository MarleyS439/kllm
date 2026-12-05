# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
import json
import os
import tempfile
import unittest
from unittest import mock

from kllm.core import providers


class FakeResponse:
    def __init__(self, status=200, payload=None, lines=None):
        self.status_code = status
        self._payload = payload
        self._lines = lines or []

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_lines(self, decode_unicode=False):
        for line in self._lines:
            yield line.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class OllamaTest(unittest.TestCase):
    def test_list_models_parses_tags(self):
        payload = {
            "models": [
                {
                    "name": "qwen2.5:3b-instruct",
                    "size": 1929912432,
                    "details": {"family": "qwen2", "parameter_size": "3.1B", "quantization_level": "Q4_K_M"},
                },
                {"name": "bare-model", "details": None},
            ]
        }
        with mock.patch.object(providers.requests, "get", return_value=FakeResponse(payload=payload)) as get:
            models = providers.list_ollama_models("http://localhost:11434/")
        get.assert_called_once_with("http://localhost:11434/api/tags", timeout=4.0)
        self.assertEqual(models[0]["name"], "qwen2.5:3b-instruct")
        self.assertEqual(models[0]["param_size"], "3.1B")
        self.assertEqual(models[0]["size_gb"], 1.8)
        self.assertEqual(models[1], {
            "name": "bare-model", "size_gb": 0.0, "family": "", "param_size": "", "quantization": "",
            "capabilities": [], "context_length": 0,
        })

    def test_model_status_from_ps(self):
        payload = {"models": [{"name": "qwen3:1.7b", "size": 2 * 1024 ** 3, "size_vram": 1024 ** 3}]}
        with mock.patch.object(providers.requests, "get", return_value=FakeResponse(payload=payload)) as get:
            loaded = providers.ollama_model_status("http://localhost:11434", "qwen3:1.7b")
            other = providers.ollama_model_status("http://localhost:11434", "llama3.2:latest")
        get.assert_called_with("http://localhost:11434/api/ps", timeout=2.0)
        self.assertTrue(loaded["online"] and loaded["loaded"])
        self.assertEqual(loaded["info"]["gpu_percent"], 50)
        self.assertTrue(other["online"])
        self.assertFalse(other["loaded"])

    def test_model_status_offline(self):
        with mock.patch.object(providers.requests, "get", side_effect=ConnectionError("refused")):
            st = providers.ollama_model_status("http://localhost:11434", "m")
        self.assertFalse(st["online"])
        self.assertFalse(st["loaded"])


class LlamafileServerTest(unittest.TestCase):
    def test_online_with_models(self):
        def fake_get(url, timeout):
            if url.endswith("/props"):  # llamafile 0.9 has no chat template in /props
                return FakeResponse(payload={"total_slots": 1})
            return FakeResponse(payload={"data": [{"id": "llava"}, {"id": ""}]})

        with mock.patch.object(providers.requests, "get", side_effect=fake_get):
            info = providers.check_llamafile_server("http://127.0.0.1:8080")
        self.assertEqual(
            info,
            {"online": True, "loading": False, "models": ["llava"], "thinking": "none", "vision": False},
        )

    def test_thinking_and_vision_from_props(self):
        props = {
            "chat_template": "{% if enable_thinking %}<think>{% endif %}",
            "modalities": {"vision": True, "audio": False},
        }
        with mock.patch.object(providers.requests, "get", return_value=FakeResponse(payload=props)):
            caps = providers.llamafile_capabilities("http://127.0.0.1:8080")
        self.assertEqual(caps, {"thinking": "toggle", "vision": True})
        self.assertEqual(providers.thinking_mode_from_template("<think>{{ x }}</think>"), "always")
        self.assertEqual(providers.thinking_mode_from_template("{{ messages }}"), "none")

    def test_loading(self):
        def fake_get(url, timeout):
            if url.endswith("/v1/models"):
                raise ConnectionError("not yet")
            return FakeResponse(status=503)

        with mock.patch.object(providers.requests, "get", side_effect=fake_get):
            info = providers.check_llamafile_server("http://127.0.0.1:8080")
        self.assertEqual(info, {"online": False, "loading": True, "models": []})

    def test_offline(self):
        with mock.patch.object(providers.requests, "get", side_effect=ConnectionError("down")):
            info = providers.check_llamafile_server("http://127.0.0.1:8080")
        self.assertFalse(info["online"])
        self.assertFalse(info["loading"])


    def test_new_llama_cpp_model_list_and_503(self):
        resp = FakeResponse(payload={"models": [{"name": "/zip/Qwen3.5-0.8B-Q8_0.gguf"}]})
        with mock.patch.object(providers.requests, "get", return_value=resp):
            info = providers.check_llamafile_server("http://127.0.0.1:8080")
        self.assertEqual(info["models"], ["Qwen3.5-0.8B-Q8_0.gguf"])
        with mock.patch.object(providers.requests, "get", return_value=FakeResponse(status=503)):
            info = providers.check_llamafile_server("http://127.0.0.1:8080")
        self.assertEqual(info, {"online": False, "loading": True, "models": []})


class LlamafileDiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = self.tmp.name
        patcher = mock.patch.dict(os.environ, {"HOME": home, "XDG_CONFIG_HOME": os.path.join(home, ".config")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _write(self, rel, data=b"MZqFpD='\n"):
        path = os.path.join(self.tmp.name, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_finds_llamafiles_one_level_deep_and_localized_downloads(self):
        self._write("a.llamafile")
        self._write("Downloads/b.llamafile")
        self._write("Baixados/c.LLAMAFILE")
        self._write("deep/er/ignored.llamafile")
        self._write("notes.txt", b"hello")
        self._write(".config/user-dirs.dirs", b'XDG_DOWNLOAD_DIR="$HOME/Baixados"\n')
        names = [f["name"] for f in providers.discover_llamafiles()]
        self.assertEqual(names, ["a.llamafile", "b.llamafile", "c.LLAMAFILE"])

    def test_extra_paths_are_included_once(self):
        path = self._write("x/model.llamafile")
        found = providers.discover_llamafiles([path, path])
        self.assertEqual([f["path"] for f in found], [path])

    def test_inspect_format(self):
        ape = self._write("ape.llamafile", b"MZqFpD='\n" + b"\0" * 16)
        elf = self._write("elf.llamafile", b"\x7fELF" + b"\0" * 16)
        pe = self._write("pe.llamafile", b"MZ\x90\0" + b"\0" * 16)
        junk = self._write("junk.llamafile", b"hello world, not a binary")
        self.assertEqual(providers.inspect_llamafile_format(ape)["kind"], "ape")
        self.assertTrue(providers.inspect_llamafile_format(ape)["valid"])
        self.assertEqual(providers.inspect_llamafile_format(elf)["kind"], "elf")
        self.assertEqual(providers.inspect_llamafile_format(pe)["kind"], "pe")
        self.assertFalse(providers.inspect_llamafile_format(pe)["valid"])
        self.assertEqual(providers.inspect_llamafile_format(junk)["kind"], "unknown")
        missing = providers.inspect_llamafile_format(os.path.join(self.tmp.name, "nope"))
        self.assertEqual(missing["kind"], "error")


class StreamParsingTest(unittest.TestCase):
    """The chat worker turns streamed JSON lines into tokens and stats."""

    def _worker(self, provider):
        from kllm.core.workers import ChatStreamWorker

        worker = ChatStreamWorker(provider, "http://127.0.0.1:1", "m", [{"role": "user", "content": "hi"}])
        tokens = []
        worker.token_received.connect(tokens.append)
        worker.thinking = []
        worker.thinking_received.connect(worker.thinking.append)
        return worker, tokens

    def test_ollama_thinking_field_and_inline_tags(self):
        lines = [
            json.dumps({"message": {"thinking": "let me ", "content": ""}}),
            json.dumps({"message": {"thinking": "see", "content": ""}}),
            json.dumps({"message": {"content": "<thi"}}),
            json.dumps({"message": {"content": "nk>more</think>\n\nAnswer"}}),
            json.dumps({"done": True, "eval_count": 5, "eval_duration": 1_000_000_000,
                        "prompt_eval_count": 12, "load_duration": 2_500_000_000}),
        ]
        worker, tokens = self._worker("ollama")
        worker.num_ctx = 16384
        worker.think = False
        with mock.patch("kllm.core.workers.requests.post", return_value=FakeResponse(lines=lines)) as post:
            stats = worker._run_ollama(0.0)
        self.assertEqual("".join(worker.thinking), "let me seemore")
        self.assertEqual("".join(tokens), "Answer")
        self.assertEqual(stats["prompt_tokens"], 12)
        self.assertEqual(stats["load_ms"], 2500)
        self.assertEqual(post.call_args.kwargs["json"]["options"]["num_ctx"], 16384)
        self.assertIs(post.call_args.kwargs["json"]["think"], False)

    def test_openai_reasoning_content_and_timings(self):
        lines = [
            "data: " + json.dumps({"choices": [{"delta": {"reasoning_content": "hmm"}}]}),
            "data: " + json.dumps({"choices": [{"delta": {"content": "391"}}]}),
            "data: " + json.dumps({"choices": [], "timings": {"predicted_n": 7, "predicted_per_second": 4.25,
                                                             "prompt_n": 25}}),
            "data: [DONE]",
        ]
        worker, tokens = self._worker("llamafile")
        worker.think = True
        with mock.patch("kllm.core.workers.requests.post", return_value=FakeResponse(lines=lines)) as post:
            stats = worker._run_openai_compat(0.0)
        self.assertEqual(post.call_args.kwargs["json"]["chat_template_kwargs"], {"enable_thinking": True})
        self.assertEqual(worker.thinking, ["hmm"])
        self.assertEqual("".join(tokens), "391")
        self.assertEqual(stats["eval_count"], 7)
        self.assertEqual(stats["tokens_per_sec"], 4.2)
        self.assertEqual(stats["prompt_tokens"], 25)

    def test_http_error_body_is_shown(self):
        worker, _tokens = self._worker("llamafile")
        resp = FakeResponse(status=400, payload={"error": {"message": "request exceeds the context size"}})
        with mock.patch("kllm.core.workers.requests.post", return_value=resp):
            with self.assertRaisesRegex(RuntimeError, "exceeds the context size"):
                worker._run_openai_compat(0.0)

    def test_ollama_stream(self):
        lines = [
            json.dumps({"message": {"content": "Hel"}, "done": False}),
            "",
            json.dumps({"message": {"content": "lo"}, "done": False}),
            json.dumps({"done": True, "eval_count": 20, "eval_duration": 2_000_000_000}),
        ]
        worker, tokens = self._worker("ollama")
        with mock.patch("kllm.core.workers.requests.post", return_value=FakeResponse(lines=lines)) as post:
            stats = worker._run_ollama(0.0)
        self.assertEqual("".join(tokens), "Hello")
        self.assertEqual(stats["eval_count"], 20)
        self.assertEqual(stats["tokens_per_sec"], 10.0)
        self.assertEqual(post.call_args.kwargs["json"]["options"]["num_predict"], 4096)

    def test_ollama_error_is_raised(self):
        worker, _tokens = self._worker("ollama")
        lines = [json.dumps({"error": "model not found"})]
        with mock.patch("kllm.core.workers.requests.post", return_value=FakeResponse(lines=lines)):
            with self.assertRaisesRegex(RuntimeError, "model not found"):
                worker._run_ollama(0.0)

    def test_openai_compatible_stream_strips_stop_tokens(self):
        lines = [
            "data: " + json.dumps({"choices": [{"delta": {"content": "Hi"}}]}),
            ": keep-alive",
            "data: " + json.dumps({"choices": [{"delta": {"content": " there<|im_end|>"}}]}),
            "data: " + json.dumps({"choices": []}),
            "data: [DONE]",
            "data: " + json.dumps({"choices": [{"delta": {"content": "ignored"}}]}),
        ]
        worker, tokens = self._worker("llamafile")
        with mock.patch("kllm.core.workers.requests.post", return_value=FakeResponse(lines=lines)):
            stats = worker._run_openai_compat(0.0)
        self.assertEqual("".join(tokens), "Hi there")
        self.assertEqual(stats["eval_count"], 2)


if __name__ == "__main__":
    unittest.main()
