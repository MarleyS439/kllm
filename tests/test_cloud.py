# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""Online services: credentials from KWallet (own or Kepler's), model lists, chat endpoint and image generation."""
import base64
import json
import unittest
from unittest import mock

from kllm.core import cloud, wallet


class FakeResponse:
    def __init__(self, status=200, payload=None, content=b"", content_type="application/json", lines=None):
        self.status_code = status
        self._payload = payload
        self.content = content
        self.headers = {"content-type": content_type}
        self.text = json.dumps(payload) if payload is not None else ""
        self.reason = "reason"
        self._lines = lines or []

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload

    def iter_lines(self, decode_unicode=False):
        for line in self._lines:
            yield line.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class CredentialsTest(unittest.TestCase):
    def setUp(self):
        cloud._cache.clear()
        self.addCleanup(cloud._cache.clear)
        patcher = mock.patch.dict("os.environ", {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for var in ("GEMINI_API_KEY", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN", "OPENAI_API_KEY"):
            patcher = mock.patch.dict("os.environ", {var: ""})
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_kepler_entries_are_read_from_its_folder(self):
        store = {("Kepler", "api-gemini"): "AIza-gemini-key-1234",
                 ("Kepler", "cloudflare"): json.dumps({"account": "a" * 32, "token": "tok-123456789012"})}
        with mock.patch.object(wallet, "read", side_effect=lambda key, folder=wallet.FOLDER: store.get((folder, key))):
            settings = {"cloud": {"gemini": {"source": "kepler"}, "cloudflare": {"source": "kepler"}}}
            self.assertEqual(cloud.credentials("gemini", settings), {"key": "AIza-gemini-key-1234"})
            self.assertEqual(cloud.credentials("cloudflare", settings), {"account": "a" * 32, "token": "tok-123456789012"})
        self.assertEqual(cloud.configured(settings), ["gemini", "cloudflare"])
        self.assertEqual(cloud.hint({"key": "AIza-gemini-key-1234"}), "…1234")

    def test_own_key_is_saved_in_kwallet_and_settings_keep_no_secret(self):
        store = {}
        with mock.patch.object(wallet, "write", side_effect=lambda k, v, folder=wallet.FOLDER: store.__setitem__((folder, k), v)), \
                mock.patch.object(wallet, "read", side_effect=lambda k, folder=wallet.FOLDER: store.get((folder, k))):
            settings = {}
            cloud.save("openai", {"key": "sk-secret-000000", "base_url": "https://openrouter.ai/api/v1/"}, settings)
            self.assertEqual(store[("KLLM", "openai")], json.dumps({"key": "sk-secret-000000"}))
            self.assertEqual(settings["cloud"]["openai"], {"source": "kllm", "base_url": "https://openrouter.ai/api/v1"})
            self.assertNotIn("sk-secret", json.dumps(settings))
            cloud._cache.clear()
            values = cloud.credentials("openai", settings)
        self.assertEqual(values, {"key": "sk-secret-000000", "base_url": "https://openrouter.ai/api/v1"})
        self.assertEqual(cloud.chat_endpoint("openai", values)[0], "https://openrouter.ai/api/v1/chat/completions")

    def test_ollama_api_uses_address_without_wallet_secret(self):
        settings = {}
        cloud.save("ollama-api", {"base_url": "http://ollama.local:11434/"}, settings)
        self.assertEqual(settings["cloud"]["ollama-api"], {
            "source": "kllm", "base_url": "http://ollama.local:11434"
        })
        self.assertEqual(cloud.credentials("ollama-api", settings), {
            "base_url": "http://ollama.local:11434"
        })
        self.assertIn("ollama-api", cloud.configured(settings))

    def test_not_configured(self):
        self.assertIsNone(cloud.credentials("gemini", {}))
        self.assertEqual(cloud.configured({}), [])


class ModelsTest(unittest.TestCase):
    def test_gemini_chat_and_image_models(self):
        payload = {"models": [
            {"name": "models/gemini-3.5-flash", "displayName": "Gemini 3.5 Flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.5-flash-image", "displayName": "Nano Banana", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/imagen-4.0-generate-001", "displayName": "Imagen 4", "supportedGenerationMethods": ["predict"]},
            {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
            {"name": "models/gemini-2.5-flash-preview-tts", "supportedGenerationMethods": ["generateContent"]},
        ]}
        with mock.patch.object(cloud.requests, "get", return_value=FakeResponse(payload=payload)) as get:
            models = cloud.list_models("gemini", {"key": "k"})
        self.assertEqual(get.call_args.kwargs["headers"], {"x-goog-api-key": "k"})
        by_id = {m["id"]: m for m in models}
        self.assertEqual(set(by_id), {"gemini-3.5-flash", "gemini-2.5-flash-image", "imagen-4.0-generate-001"})
        self.assertEqual(by_id["gemini-3.5-flash"]["kind"], "chat")
        self.assertEqual((by_id["gemini-2.5-flash-image"]["kind"], by_id["gemini-2.5-flash-image"]["api"]), ("image", "gemini"))
        self.assertEqual(by_id["imagen-4.0-generate-001"]["api"], "imagen")
        self.assertEqual(models[0]["id"], "gemini-3.5-flash")

    def test_ollama_api_models_and_native_chat_endpoint(self):
        payload = {"models": [
            {"name": "llava:latest", "capabilities": ["vision"]},
            {"name": "qwen3:8b", "capabilities": ["thinking"]},
        ]}
        with mock.patch.object(cloud.requests, "get", return_value=FakeResponse(payload=payload)) as get:
            models = cloud.list_models("ollama-api", {"base_url": "http://ollama.local:11434/"})
        self.assertEqual(get.call_args.args[0], "http://ollama.local:11434/api/tags")
        by_id = {m["id"]: m for m in models}
        self.assertEqual(by_id["llava:latest"]["kind"], "chat")
        self.assertTrue(by_id["llava:latest"]["vision"])
        self.assertTrue(by_id["qwen3:8b"]["thinking"])
        url, headers = cloud.chat_endpoint("ollama-api", {"base_url": "http://ollama.local:11434/"})
        self.assertEqual(url, "http://ollama.local:11434/api/chat")
        self.assertEqual(headers, {})

    def test_cloudflare_tasks(self):
        def fake_get(url, headers, timeout):
            if "Text-to-Image" in url:
                return FakeResponse(payload={"success": True, "result": [{"name": "@cf/black-forest-labs/flux-1-schnell"}]})
            return FakeResponse(payload={"success": True, "result": [
                {"name": "@cf/meta/llama-3.3-70b-instruct-fp8-fast"},
                {"name": "@cf/meta/llama-guard-3-8b"},
                {"name": "@cf/old/model", "properties": [{"property_id": "planned_deprecation_date", "value": "2026"}]},
            ]})

        with mock.patch.object(cloud.requests, "get", side_effect=fake_get):
            models = cloud.list_models("cloudflare", {"account": "a" * 32, "token": "t"})
        self.assertEqual([(m["id"], m["kind"]) for m in models],
                         [("@cf/meta/llama-3.3-70b-instruct-fp8-fast", "chat"), ("@cf/black-forest-labs/flux-1-schnell", "image")])

    def test_refused_key_and_quota_messages(self):
        with mock.patch.object(cloud.requests, "get", return_value=FakeResponse(403, {"error": {"message": "API key not valid"}})):
            with self.assertRaisesRegex(cloud.CloudError, "refused the key.*API key not valid"):
                cloud.list_models("gemini", {"key": "bad"})
        resp = FakeResponse(429, [{"error": {"code": 429, "message": "You exceeded your current quota"}}])
        with mock.patch.object(cloud.requests, "post", return_value=resp):
            with self.assertRaisesRegex(cloud.CloudError, "quota.*exceeded your current quota"):
                cloud.generate_image("gemini", {"key": "k"}, {"id": "gemini-2.5-flash-image", "api": "gemini"}, "a cat")


class ImagesTest(unittest.TestCase):
    PNG = base64.b64encode(b"\x89PNG fake").decode()

    def test_gemini_image_with_picture_to_edit(self):
        payload = {"candidates": [{"content": {"parts": [{"text": "Here it is"},
                                                         {"inlineData": {"mimeType": "image/png", "data": self.PNG}}]}}]}
        with mock.patch.object(cloud.requests, "post", return_value=FakeResponse(payload=payload)) as post:
            images, text = cloud.generate_image("gemini", {"key": "k"}, {"id": "gemini-2.5-flash-image", "api": "gemini"},
                                                "make the sky purple", [{"mime": "image/jpeg", "data": "AAAA"}])
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["generationConfig"]["responseModalities"], ["TEXT", "IMAGE"])
        self.assertEqual(body["contents"][0]["parts"][1], {"inline_data": {"mime_type": "image/jpeg", "data": "AAAA"}})
        self.assertEqual(images, [{"mime": "image/png", "data": self.PNG}])
        self.assertEqual(text, "Here it is")

    def test_imagen_predict(self):
        payload = {"predictions": [{"bytesBase64Encoded": self.PNG, "mimeType": "image/png"}]}
        with mock.patch.object(cloud.requests, "post", return_value=FakeResponse(payload=payload)) as post:
            images, _ = cloud.generate_image("gemini", {"key": "k"}, {"id": "imagen-4.0-generate-001", "api": "imagen"}, "a fox")
        self.assertTrue(post.call_args.args[0].endswith("/models/imagen-4.0-generate-001:predict"))
        self.assertEqual(images[0]["data"], self.PNG)

    def test_cloudflare_json_and_binary_answers(self):
        values = {"account": "a" * 32, "token": "t"}
        with mock.patch.object(cloud.requests, "post", return_value=FakeResponse(payload={"result": {"image": "/9j/abc"}})) as post:
            images, _ = cloud.generate_image("cloudflare", values, {"id": "@cf/black-forest-labs/flux-1-schnell"}, "a lighthouse")
        self.assertTrue(post.call_args.args[0].endswith("/ai/run/@cf/black-forest-labs/flux-1-schnell"))
        self.assertEqual(images, [{"mime": "image/jpeg", "data": "/9j/abc"}])
        binary = FakeResponse(content=b"\x89PNG", content_type="image/png")
        with mock.patch.object(cloud.requests, "post", return_value=binary):
            images, _ = cloud.generate_image("cloudflare", values, {"id": "@cf/stabilityai/sdxl"}, "a lighthouse")
        self.assertEqual(images, [{"mime": "image/png", "data": base64.b64encode(b"\x89PNG").decode()}])


class CloudChatTest(unittest.TestCase):
    def test_ollama_api_native_chat(self):
        from kllm.core.workers import ChatStreamWorker

        worker = ChatStreamWorker(
            "ollama-api", "http://ollama.local:11434", "llava:latest",
            [{"role": "user", "content": "hi"}],
        )
        tokens = []
        worker.token_received.connect(tokens.append)
        lines = [
            json.dumps({"message": {"content": "Hello"}, "done": True,
                       "eval_count": 2, "prompt_eval_count": 5, "eval_duration": 1_000_000_000}),
        ]
        with mock.patch("kllm.core.workers.requests.post", return_value=FakeResponse(lines=lines)) as post:
            stats = worker._run_ollama(0.0)
        self.assertEqual(post.call_args.args[0], "http://ollama.local:11434/api/chat")
        self.assertEqual("".join(tokens), "Hello")
        self.assertEqual(stats["eval_count"], 2)

    def test_online_chat_sends_key_and_no_local_options(self):
        from kllm.core.workers import ChatStreamWorker

        url, headers = cloud.chat_endpoint("gemini", {"key": "k"})
        worker = ChatStreamWorker("gemini", url, "gemini-3.5-flash", [{"role": "user", "content": "oi"}],
                                  think=True, url=url, headers=headers)
        tokens = []
        worker.token_received.connect(tokens.append)
        lines = ["data: " + json.dumps({"choices": [{"delta": {"content": "Olá"}}]}),
                 "data: " + json.dumps({"choices": [], "usage": {"completion_tokens": 2, "prompt_tokens": 5}}),
                 "data: [DONE]"]
        with mock.patch("kllm.core.workers.requests.post", return_value=FakeResponse(lines=lines)) as post:
            stats = worker._run_openai_compat(0.0)
        self.assertEqual(post.call_args.args[0], "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer k"})
        body = post.call_args.kwargs["json"]
        self.assertNotIn("stop", body)
        self.assertNotIn("chat_template_kwargs", body)
        self.assertEqual("".join(tokens), "Olá")
        self.assertEqual(stats["eval_count"], 2)


if __name__ == "__main__":
    unittest.main()
