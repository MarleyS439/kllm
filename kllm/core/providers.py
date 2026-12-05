# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Provider discovery and helpers for Ollama and Llamafile.
"""
import os
import shutil
from typing import Dict, List, Any
import requests


def _xdg_user_dir(name: str) -> str:
    """Read a folder such as XDG_DOWNLOAD_DIR from ~/.config/user-dirs.dirs (localized names)."""
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    try:
        with open(os.path.join(config, "user-dirs.dirs"), "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith(f"{name}="):
                    value = line.split("=", 1)[1].strip().strip('"')
                    return os.path.expandvars(value.replace("$HOME", os.path.expanduser("~")))
    except OSError:
        pass
    return ""


def search_dirs() -> List[str]:
    """Folders scanned (one level deep) for *.llamafile files."""
    candidates = [
        os.path.expanduser("~"),
        _xdg_user_dir("XDG_DOWNLOAD_DIR"),
        os.path.expanduser("~/Downloads"),
        os.path.expanduser("~/Applications"),
        os.path.expanduser("~/.llamafile"),
        os.path.expanduser("~/llamafile"),
        os.path.expanduser("~/models"),
    ]
    result: List[str] = []
    for path in candidates:
        if path and path not in result:
            result.append(path)
    return result


def list_ollama_models(base_url: str, timeout: float = 4.0) -> List[Dict[str, Any]]:
    """Fetch installed models from Ollama GET /api/tags."""
    url = base_url.rstrip("/") + "/api/tags"
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    models = []
    for item in data.get("models", []):
        name = item.get("name", "")
        size_bytes = item.get("size", 0)
        details = item.get("details", {}) or {}
        models.append({
            "name": name,
            "size_gb": round(size_bytes / (1024 ** 3), 2) if size_bytes else 0.0,
            "family": details.get("family", ""),
            "param_size": details.get("parameter_size", ""),
            "quantization": details.get("quantization_level", ""),
            "capabilities": item.get("capabilities") or [],
            "context_length": int(details.get("context_length") or 0),
        })
    return models


def list_ollama_running(base_url: str, timeout: float = 2.0) -> List[Dict[str, Any]]:
    """Models Ollama currently holds in memory (GET /api/ps)."""
    url = base_url.rstrip("/") + "/api/ps"
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    running = []
    for item in resp.json().get("models", []) or []:
        size = int(item.get("size") or 0)
        vram = int(item.get("size_vram") or 0)
        running.append({
            "name": item.get("name") or item.get("model", ""),
            "size_gb": round(size / (1024 ** 3), 2) if size else 0.0,
            "gpu_percent": round(100 * vram / size) if size else 0,
            "expires_at": item.get("expires_at", ""),
            "context_length": int(item.get("context_length") or 0),
        })
    return running


def ollama_model_status(base_url: str, model: str, timeout: float = 2.0) -> Dict[str, Any]:
    """Is Ollama reachable, and is `model` loaded in memory?"""
    try:
        running = list_ollama_running(base_url, timeout=timeout)
    except Exception as e:
        return {"online": False, "loaded": False, "error": str(e), "running": []}
    match = next((r for r in running if r["name"] == model), None)
    return {"online": True, "loaded": match is not None, "info": match or {}, "running": running}


def discover_llamafiles(extra_paths: List[str] | None = None) -> List[Dict[str, Any]]:
    """Find local .llamafile executables on disk."""
    found: Dict[str, Dict[str, Any]] = {}

    def _add_file(path: str):
        abs_path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isfile(abs_path):
            return
        if abs_path in found:
            return
        size_mb = round(os.path.getsize(abs_path) / (1024 ** 2), 1)
        found[abs_path] = {
            "name": os.path.basename(abs_path),
            "path": abs_path,
            "size_mb": size_mb,
            "executable": os.access(abs_path, os.X_OK),
        }

    for p in (extra_paths or []):
        _add_file(p)

    for base_dir in search_dirs():
        if not os.path.isdir(base_dir):
            continue
        try:
            for entry in os.scandir(base_dir):
                if entry.is_file() and entry.name.lower().endswith(".llamafile"):
                    _add_file(entry.path)
                elif entry.is_dir() and not entry.name.startswith("."):
                    try:
                        for sub in os.scandir(entry.path):
                            if sub.is_file() and sub.name.lower().endswith(".llamafile"):
                                _add_file(sub.path)
                    except OSError:
                        pass
        except OSError:
            pass

    return sorted(found.values(), key=lambda x: x["name"].lower())


def inspect_llamafile_format(path: str) -> Dict[str, Any]:
    """Validate whether a file is a Cosmopolitan APE, native ELF, or plain PE."""
    try:
        with open(path, "rb") as f:
            magic = f.read(16)
    except OSError as e:
        return {"valid": False, "kind": "error", "error": str(e)}

    is_ape = magic.startswith(b"MZqFpD") or magic.startswith(b"jartsr")
    is_elf = magic.startswith(b"\x7fELF")
    is_pe_only = magic.startswith(b"MZ") and not is_ape

    ape_loader = shutil.which("ape") or ""
    wine_binfmt = os.path.exists("/proc/sys/fs/binfmt_misc/DOSWin")
    ape_binfmt = os.path.exists("/proc/sys/fs/binfmt_misc/APE")

    if is_ape:
        kind = "ape"
    elif is_elf:
        kind = "elf"
    elif is_pe_only:
        kind = "pe"
    else:
        kind = "unknown"

    return {
        "valid": is_ape or is_elf,
        "kind": kind,
        "is_ape": is_ape,
        "is_elf": is_elf,
        "ape_loader": ape_loader,
        "binfmt_wine_conflict": wine_binfmt and not ape_binfmt,
    }


def thinking_mode_from_template(template: str) -> str:
    """"toggle" when the chat template has an enable_thinking switch, "always" when it
    only knows <think> blocks, "none" otherwise."""
    if "enable_thinking" in template:
        return "toggle"
    if "<think>" in template:
        return "always"
    return "none"


def llamafile_capabilities(base_url: str, timeout: float = 1.5) -> Dict[str, Any]:
    """Thinking and vision support, read from GET /props (llamafile 0.10 and newer).

    Older servers do not publish their chat template, so nothing is known there.
    """
    try:
        resp = requests.get(f"{base_url.rstrip('/')}/props", timeout=timeout)
        if resp.status_code != 200:
            return {}
        data = resp.json()
    except Exception:
        return {}
    modalities = data.get("modalities") or {}
    return {
        "thinking": thinking_mode_from_template(data.get("chat_template") or ""),
        "vision": bool(modalities.get("vision")) if isinstance(modalities, dict) else False,
    }


def check_llamafile_server(base_url: str, timeout: float = 1.5) -> Dict[str, Any]:
    """Check if an OpenAI-compatible Llamafile server is reachable."""
    base = base_url.rstrip("/")
    try:
        resp = requests.get(f"{base}/v1/models", timeout=timeout)
        if resp.status_code == 200:
            data = resp.json()
            models = [m.get("id", "") for m in data.get("data", []) or [] if m.get("id")]
            if not models:  # newer llama.cpp servers also list {"models": [{"name": ...}]}
                models = [m.get("name", "") for m in data.get("models", []) or [] if m.get("name")]
            models = [os.path.basename(m) if m.startswith("/zip/") else m for m in models]
            info = {"online": True, "loading": False, "models": models or ["llamafile"]}
            info.update(llamafile_capabilities(base, timeout))
            return info
        if resp.status_code == 503:
            return {"online": False, "loading": True, "models": []}
    except Exception:
        pass
    try:
        resp = requests.get(f"{base}/health", timeout=timeout)
        if resp.status_code == 200:
            return {"online": True, "loading": False, "models": ["llamafile"]}
        if resp.status_code == 503:
            return {"online": False, "loading": True, "models": []}
    except Exception:
        pass
    return {"online": False, "loading": False, "models": []}
