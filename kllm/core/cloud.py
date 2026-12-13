# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Online models: Google Gemini, Cloudflare Workers AI and any OpenAI-compatible API (OpenAI, OpenRouter, Groq...).

Chat goes through the OpenAI-compatible endpoint each service offers, so it streams exactly like a Llamafile.
Image models get their own calls: Gemini image models (generateContent with image output) and Imagen (predict),
Cloudflare text-to-image models (FLUX, Stable Diffusion) and OpenAI images.

Credentials live in KWallet (wallet.py): KLLM's own entry for the service, or the one Kepler saved ("use Kepler's
key"). Which one is used is kept in the settings, never the secret itself. Environment variables (GEMINI_API_KEY,
CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN, OPENAI_API_KEY) also work, and win.
"""
import base64
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import requests

from kllm.core import net, wallet
from kllm.i18n import _

GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"
CLOUDFLARE_API = "https://api.cloudflare.com/client/v4/accounts/{account}"
OPENAI_API = "https://api.openai.com/v1"
TIMEOUT = 20
IMAGE_TIMEOUT = 180

net.install()


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    # Fields of the credentials: "key", "account", "token", "base_url"
    fields: Tuple[str, ...]
    signup_url: str
    # Entry in Kepler's KWallet folder, and its format ("key": the value is the key; "json": account and token)
    kepler_entry: str = ""
    kepler_format: str = "key"
    env: Dict[str, str] = field(default_factory=dict)


SERVICES: Dict[str, Service] = {
    "gemini": Service("gemini", "Gemini", ("key",), "https://aistudio.google.com/apikey", "api-gemini", "key",
                      {"key": "GEMINI_API_KEY"}),
    "cloudflare": Service("cloudflare", "Cloudflare Workers AI", ("account", "token"),
                          "https://dash.cloudflare.com/?to=/:account/ai/workers-ai", "cloudflare", "json",
                          {"account": "CLOUDFLARE_ACCOUNT_ID", "token": "CLOUDFLARE_API_TOKEN"}),
    "openai": Service("openai", "OpenAI-compatible", ("base_url", "key"), "https://platform.openai.com/api-keys",
                      "api-openai", "key", {"key": "OPENAI_API_KEY"}),
    "ollama-api": Service("ollama-api", "Ollama API", ("base_url",), "https://ollama.com/download",
                          "", "key", {}),
}

# Read once per session: KWallet may ask for its password
_cache: Dict[str, Optional[Dict[str, str]]] = {}


class CloudError(RuntimeError):
    """A service refused or failed; the message is shown to the user."""


def is_cloud(provider: str) -> bool:
    """Indicates whether `provider` is configurable through the API services dialog.

    Args:
        `provider`: Identificador do provedor selecionado.

    Returns:
        `True` para Gemini, Cloudflare, OpenAI-compatible e Ollama API.
    """
    return provider in SERVICES


# ------------------------------------------------------------------ credentials

def _from_env(service: Service) -> Optional[Dict[str, str]]:
    if not service.env:
        return None
    values = {name: os.getenv(var, "").strip() for name, var in service.env.items()}
    return values if all(values.values()) else None


def _parse_kepler(service: Service, raw: Optional[str]) -> Optional[Dict[str, str]]:
    raw = (raw or "").strip()
    if not raw:
        return None
    if service.kepler_format == "json":
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        values = {name: str(data.get(name, "")).strip() for name in service.fields}
        return values if all(values.values()) else None
    return {"key": raw}


def kepler_credentials(name: str) -> Optional[Dict[str, str]]:
    """The credentials Kepler saved for this service, if any (blocks while KWallet asks for its password)."""
    service = SERVICES[name]
    if not service.kepler_entry:
        return None
    return _parse_kepler(service, wallet.read(service.kepler_entry, wallet.KEPLER_FOLDER))


def kepler_has(name: str) -> bool:
    service = SERVICES[name]
    return bool(service.kepler_entry) and service.kepler_entry in wallet.entries(wallet.KEPLER_FOLDER)


def credentials(name: str, settings: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Returns credentials/configuration for `name` in the current session.

    Args:
        `name`: Service identifier in `SERVICES`.
        `settings`: Persisted KLLM settings.

    Returns:
        Credentials/configuration, or `None` when the service is not configured.
    """
    service = SERVICES[name]
    if name == "ollama-api":
        base = (settings.get("cloud", {}).get(name) or {}).get("base_url")
        return {"base_url": (base or "http://localhost:11434").rstrip("/")} if base else None
    found = _from_env(service)
    if found:
        return _with_base(name, found, settings)
    if name not in _cache:
        source = (settings.get("cloud", {}).get(name) or {}).get("source", "")
        if source == "kepler":
            _cache[name] = kepler_credentials(name)
        elif source == "kllm":
            try:
                data = json.loads(wallet.read(name) or "{}")
            except ValueError:
                data = {}
            values = {k: str(data.get(k, "")).strip() for k in service.fields if k != "base_url"}
            _cache[name] = values if values and all(values.values()) else None
        else:
            _cache[name] = None
    found = _cache[name]
    return _with_base(name, found, settings) if found else None


def _with_base(name: str, values: Dict[str, str], settings: Dict[str, Any]) -> Dict[str, str]:
    if "base_url" in SERVICES[name].fields:
        base = (settings.get("cloud", {}).get(name) or {}).get("base_url") or values.get("base_url") or OPENAI_API
        values = {**values, "base_url": base.rstrip("/")}
    return values


def configured(settings: Dict[str, Any]) -> List[str]:
    """Services set up in the settings (without touching KWallet), in display order."""
    chosen = settings.get("cloud", {})
    return [name for name, service in SERVICES.items() if (chosen.get(name) or {}).get("source") or _from_env(service)]


def save(name: str, values: Dict[str, str], settings: Dict[str, Any]) -> None:
    """Saves credentials in KWallet or configures Ollama API without a secret.

    Args:
        `name`: Service identifier.
        `values`: Fields shown in the service dialog.
        `settings`: Persisted settings updated under `cloud`.

    Raises:
        `wallet.WalletError`: When KWallet does not confirm a secret.
    """
    if name == "ollama-api":
        base = (values.get("base_url") or "http://localhost:11434").strip().rstrip("/")
        settings.setdefault("cloud", {})[name] = {"source": "kllm", "base_url": base}
        _cache[name] = {"base_url": base}
        return

    secret = {k: v.strip() for k, v in values.items() if k != "base_url"}
    wallet.write(name, json.dumps(secret))
    try:
        stored = json.loads(wallet.read(name) or "{}")
    except ValueError:
        stored = {}
    if stored != secret:
        raise wallet.WalletError(_("KWallet accepted the key, but it was not stored."))
    entry = {"source": "kllm"}
    if values.get("base_url"):
        entry["base_url"] = values["base_url"].strip().rstrip("/")
    settings.setdefault("cloud", {})[name] = entry
    _cache[name] = secret


def use_kepler(name: str, settings: Dict[str, Any], values: Dict[str, str]) -> None:
    entry = {"source": "kepler"}
    if values.get("base_url"):
        entry["base_url"] = values["base_url"].rstrip("/")
    settings.setdefault("cloud", {})[name] = entry
    _cache[name] = {k: v for k, v in values.items() if k != "base_url"}


def forget(name: str, settings: Dict[str, Any]) -> None:
    """Stop using the service; KLLM's own key is deleted from KWallet (Kepler's stays)."""
    entry = settings.get("cloud", {}).pop(name, None) or {}
    _cache.pop(name, None)
    if name == "ollama-api":
        return
    if entry.get("source") == "kllm":
        wallet.remove(name)


def hint(values: Optional[Dict[str, str]]) -> str:
    """The end of the key ("…a1b2"), to recognize it without showing it."""
    secret = (values or {}).get("key") or (values or {}).get("token") or ""
    return f"…{secret[-4:]}" if len(secret) >= 12 else ""


# ------------------------------------------------------------------ HTTP

def _error(resp: requests.Response, service: str) -> CloudError:
    try:
        data = resp.json()
    except ValueError:
        data = {}
    message = ""
    if isinstance(data, list) and data:
        data = data[0]
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            message = err.get("message") or ""
        elif isinstance(err, str):
            message = err
        elif data.get("errors"):
            message = "; ".join(str(e.get("message", e)) for e in data["errors"] if e)
    message = message or (resp.text or "").strip()[:300] or resp.reason
    if resp.status_code in (401, 403):
        return CloudError(_("{service} refused the key (HTTP {code}): {message}").format(
            service=service, code=resp.status_code, message=message))
    if resp.status_code == 429:
        return CloudError(_("{service} quota or rate limit reached (HTTP 429): {message}").format(
            service=service, message=message))
    return CloudError(f"{service}: HTTP {resp.status_code}: {message}")


def _get(url: str, headers: Dict[str, str], service: str) -> Any:
    try:
        resp = requests.get(url, headers=headers, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise CloudError(_("Could not reach {service}: {error}").format(service=service, error=exc)) from None
    if resp.status_code >= 400:
        raise _error(resp, service)
    return resp.json()


def _post(url: str, headers: Dict[str, str], service: str, **kwargs) -> requests.Response:
    try:
        resp = requests.post(url, headers=headers, timeout=(TIMEOUT, IMAGE_TIMEOUT), **kwargs)
    except requests.RequestException as exc:
        raise CloudError(_("Could not reach {service}: {error}").format(service=service, error=exc)) from None
    if resp.status_code >= 400:
        raise _error(resp, service)
    return resp


# ------------------------------------------------------------------ models

_GEMINI_SKIP = ("embedding", "tts", "audio", "live", "veo", "robotics", "computer-use", "aqa", "lyria")


def _gemini_models(values: Dict[str, str]) -> List[Dict[str, Any]]:
    data = _get(f"{GEMINI_API}/models?pageSize=1000", {"x-goog-api-key": values["key"]}, "Gemini")
    models = []
    for m in data.get("models", []):
        model_id = m.get("name", "").removeprefix("models/")
        methods = m.get("supportedGenerationMethods") or []
        label = m.get("displayName") or model_id
        if model_id.startswith("imagen") and "predict" in methods:
            models.append({"id": model_id, "label": label, "kind": "image", "api": "imagen"})
        elif "generateContent" in methods and "image" in model_id:
            models.append({"id": model_id, "label": label, "kind": "image", "api": "gemini"})
        elif "generateContent" in methods and not any(word in model_id for word in _GEMINI_SKIP):
            models.append({"id": model_id, "label": label, "kind": "chat", "vision": model_id.startswith("gemini")})
    # Newest first: gemini-3 before gemini-2.5; then by name
    def order(m):
        version = re.search(r"(\d+(?:\.\d+)?)", m["id"])
        return (m["kind"] != "chat", not m["id"].startswith("gemini"), -float(version.group(1)) if version else 0, m["id"])
    return sorted(models, key=order)


def _cloudflare_models(values: Dict[str, str]) -> List[Dict[str, Any]]:
    base = CLOUDFLARE_API.format(account=values["account"])
    headers = {"Authorization": f"Bearer {values['token']}"}
    models = []
    for task, kind in (("Text Generation", "chat"), ("Text-to-Image", "image")):
        data = _get(f"{base}/ai/models/search?per_page=200&task={requests.utils.quote(task)}", headers, "Cloudflare")
        if not data.get("success", True):
            raise CloudError("Cloudflare: " + "; ".join(str(e.get("message", e)) for e in data.get("errors", [])))
        for m in data.get("result", []):
            model_id = m.get("name", "")
            if not model_id:
                continue
            props = {p.get("property_id"): p.get("value") for p in m.get("properties", []) if isinstance(p, dict)}
            if kind == "chat" and (props.get("planned_deprecation_date") or "guard" in model_id):
                continue
            vision = "vision" in model_id or "llava" in model_id or "vision" in (m.get("description") or "").lower()
            models.append({"id": model_id, "label": model_id.split("/")[-1], "kind": kind, "vision": vision})
    return sorted(models, key=lambda m: (m["kind"] != "chat", m["label"]))


def _ollama_api_models(values: Dict[str, str]) -> List[Dict[str, Any]]:
    base = (values.get("base_url") or "http://localhost:11434").rstrip("/")
    data = _get(f"{base}/api/tags", {}, "Ollama API")
    models = []
    for item in data.get("models", []) or []:
        model_id = item.get("name") or item.get("model", "")
        if not model_id:
            continue
        details = item.get("details") or {}
        capabilities = item.get("capabilities") or []
        thinking = "thinking" in capabilities
        vision = "vision" in capabilities
        label = model_id
        models.append({
            "id": model_id,
            "label": label,
            "kind": "chat",
            "vision": vision,
            "thinking": thinking,
            "api": "ollama",
        })
    return sorted(models, key=lambda m: m["id"])


def _openai_models(values: Dict[str, str]) -> List[Dict[str, Any]]:
    data = _get(f"{values['base_url']}/models", {"Authorization": f"Bearer {values['key']}"}, "API")
    models = []
    for m in data.get("data", []):
        model_id = m.get("id", "")
        if any(word in model_id for word in ("embedding", "whisper", "tts", "moderation", "transcribe", "realtime")):
            continue
        kind = "image" if model_id.startswith(("dall-e", "gpt-image")) else "chat"
        models.append({"id": model_id, "label": model_id, "kind": kind, "vision": True})
    return sorted(models, key=lambda m: (m["kind"] != "chat", m["id"]))


def list_models(name: str, values: Dict[str, str]) -> List[Dict[str, Any]]:
    """Lists available models and verifies that the service/API responds.

    Args:
        `name`: Identifier in `SERVICES`.
        `values`: Credentials or configured address.

    Returns:
        A list with `id`, `label`, `kind`, `vision` and extra metadata.

    Raises:
        `CloudError`: When credentials are refused or the server fails.
    """
    return {
        "gemini": _gemini_models,
        "cloudflare": _cloudflare_models,
        "openai": _openai_models,
        "ollama-api": _ollama_api_models,
    }[name](values)


# ------------------------------------------------------------------ chat

def chat_endpoint(name: str, values: Dict[str, str]) -> Tuple[str, Dict[str, str]]:
    """Returns the chat endpoint URL and headers for `name`.

    Ollama API uses `/api/chat`; other services use their compatible endpoints.
    """
    if name == "gemini":
        return f"{GEMINI_API}/openai/chat/completions", {"Authorization": f"Bearer {values['key']}"}
    if name == "cloudflare":
        base = CLOUDFLARE_API.format(account=values["account"])
        return f"{base}/ai/v1/chat/completions", {"Authorization": f"Bearer {values['token']}"}
    if name == "ollama-api":
        base = (values.get("base_url") or "http://localhost:11434").rstrip("/")
        return f"{base}/api/chat", {}
    return f"{values['base_url']}/chat/completions", {"Authorization": f"Bearer {values['key']}"}


# ------------------------------------------------------------------ images

def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def generate_image(name: str, values: Dict[str, str], model: Dict[str, Any], prompt: str,
                   images: Optional[List[Dict[str, str]]] = None) -> Tuple[List[Dict[str, str]], str]:
    """
    Create images from the prompt. `images` ({"mime", "data" base64}) go along to models that edit pictures
    (Gemini image models). Returns ([{"mime", "data"}], text the model wrote, if any). Raises CloudError.
    """
    images = images or []
    if name == "gemini" and model.get("api") == "imagen":
        resp = _post(f"{GEMINI_API}/models/{model['id']}:predict", {"x-goog-api-key": values["key"]}, "Gemini",
                     json={"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1}})
        out = [{"mime": p.get("mimeType", "image/png"), "data": p["bytesBase64Encoded"]}
               for p in resp.json().get("predictions", []) if p.get("bytesBase64Encoded")]
        return _non_empty(out, "Gemini"), ""
    if name == "gemini":
        parts: List[Dict[str, Any]] = [{"text": prompt}] if prompt else []
        parts += [{"inline_data": {"mime_type": img.get("mime", "image/png"), "data": img["data"]}} for img in images]
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}
        resp = _post(f"{GEMINI_API}/models/{model['id']}:generateContent", {"x-goog-api-key": values["key"]},
                     "Gemini", json=body)
        data = resp.json()
        out, text = [], []
        for cand in data.get("candidates", []):
            for part in (cand.get("content") or {}).get("parts", []):
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    out.append({"mime": inline.get("mimeType") or inline.get("mime_type") or "image/png",
                                "data": inline["data"]})
                elif part.get("text"):
                    text.append(part["text"])
        if not out:
            reason = (data.get("promptFeedback") or {}).get("blockReason") or ""
            detail = " ".join(text).strip() or reason
            raise CloudError(_("Gemini did not return an image.") + (f" {detail}" if detail else ""))
        return out, "\n".join(text).strip()
    if name == "cloudflare":
        url = f"{CLOUDFLARE_API.format(account=values['account'])}/ai/run/{model['id']}"
        headers = {"Authorization": f"Bearer {values['token']}"}
        try:
            resp = _post(url, headers, "Cloudflare", json={"prompt": prompt})
        except CloudError as exc:
            # Newer models (FLUX.2) take a multipart form instead of JSON
            if "multipart" not in str(exc).lower():
                raise
            resp = _post(url, headers, "Cloudflare", files={"prompt": (None, prompt)})
        if resp.headers.get("content-type", "").startswith("image/"):
            return [{"mime": resp.headers["content-type"].split(";")[0], "data": _b64(resp.content)}], ""
        result = resp.json().get("result") or {}
        image = result.get("image") if isinstance(result, dict) else None
        return _non_empty([{"mime": "image/jpeg" if image and image.startswith("/9j/") else "image/png",
                            "data": image}] if image else [], "Cloudflare"), ""
    # OpenAI-compatible
    body: Dict[str, Any] = {"model": model["id"], "prompt": prompt, "n": 1, "size": "1024x1024"}
    if model["id"].startswith("dall-e"):
        body["response_format"] = "b64_json"
    resp = _post(f"{values['base_url']}/images/generations", {"Authorization": f"Bearer {values['key']}"}, "API",
                 json=body)
    out = []
    for item in resp.json().get("data", []):
        if item.get("b64_json"):
            out.append({"mime": "image/png", "data": item["b64_json"]})
        elif item.get("url"):
            got = requests.get(item["url"], timeout=IMAGE_TIMEOUT)
            out.append({"mime": got.headers.get("content-type", "image/png").split(";")[0], "data": _b64(got.content)})
    return _non_empty(out, "API"), ""


def _non_empty(images: List[Dict[str, str]], service: str) -> List[Dict[str, str]]:
    if not images:
        raise CloudError(_("{service} did not return an image.").format(service=service))
    return images
