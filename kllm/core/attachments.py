# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
File attachments: read a file, extract its text (or keep an image), and build
the messages sent to Ollama or to an OpenAI-compatible server (Llamafile).

Text files, PDF (through pdftotext from poppler-utils), Word (.docx),
OpenDocument (.odt, .ods, .odp) and PowerPoint (.pptx) are turned into plain
text and sent inside the user message. Images are sent as images, which only
vision models (llava, moondream, qwen-vl...) understand.
"""
import base64
import mimetypes
import os
import re
import shutil
import subprocess
import zipfile
from typing import Any, Dict, List
from xml.etree import ElementTree as ET

from kllm.i18n import _

MAX_TEXT_CHARS = 120_000
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_READ_BYTES = 8 * 1024 * 1024

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
OFFICE_EXTENSIONS = {".docx", ".pptx", ".odt", ".ods", ".odp"}


class AttachmentError(Exception):
    """The file cannot be attached; the message is shown to the user."""


def _truncate(text: str) -> tuple[str, bool]:
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS], True
    return text, False


def _read_text_file(path: str) -> str:
    with open(path, "rb") as fh:
        raw = fh.read(MAX_READ_BYTES)
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if b"\x00" in raw[:8192]:
        raise AttachmentError(
            _("{name} is a binary file; only text, PDF, office documents and images can be attached.").format(
                name=os.path.basename(path)
            )
        )
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _read_pdf(path: str) -> str:
    tool = shutil.which("pdftotext")
    if not tool:
        raise AttachmentError(
            _("Reading PDF files needs the pdftotext program (package poppler or poppler-utils).")
        )
    try:
        result = subprocess.run(
            [tool, "-layout", "-enc", "UTF-8", path, "-"],
            capture_output=True,
            timeout=60,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise AttachmentError(_("Reading the PDF took too long."))
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise AttachmentError(_("Could not read the PDF: {error}").format(error=detail or result.returncode))
    text = result.stdout.decode("utf-8", errors="replace")
    if not text.strip():
        raise AttachmentError(
            _("The PDF has no text layer (it is probably scanned), so there is nothing to send.")
        )
    return text


def _xml_text(data: bytes, paragraph_tags: set[str]) -> str:
    """Join the text of an office XML part, one line per paragraph."""
    root = ET.fromstring(data)
    lines: List[str] = []
    for elem in root.iter():
        tag = elem.tag.rsplit("}", 1)[-1]
        if tag in paragraph_tags:
            text = "".join(t for t in elem.itertext())
            if text.strip():
                lines.append(text)
    return "\n".join(lines)


def _read_office(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if ext == ".docx":
                parts = ["word/document.xml"]
                tags = {"p"}
            elif ext == ".pptx":
                slides = [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]
                parts = sorted(slides, key=lambda n: int(re.findall(r"\d+", n)[-1]))
                tags = {"p"}
            else:  # OpenDocument
                parts = ["content.xml"]
                tags = {"p", "h"}
            chunks = [_xml_text(zf.read(p), tags) for p in parts if p in names]
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise AttachmentError(_("Could not read the document: {error}").format(error=e))
    text = "\n\n".join(c for c in chunks if c.strip())
    if not text.strip():
        raise AttachmentError(_("The document has no text to send."))
    return text


def load_attachment(path: str) -> Dict[str, Any]:
    """Read `path` and return an attachment dict, or raise AttachmentError.

    Text: {"name", "kind": "text", "text", "chars", "truncated"}
    Image: {"name", "kind": "image", "mime", "data" (base64), "bytes"}
    """
    if not os.path.isfile(path):
        raise AttachmentError(_("File not found: {path}").format(path=path))
    name = os.path.basename(path)
    ext = os.path.splitext(path)[1].lower()
    size = os.path.getsize(path)

    if ext in IMAGE_EXTENSIONS:
        if size > MAX_IMAGE_BYTES:
            raise AttachmentError(_("The image is larger than 20 MB."))
        with open(path, "rb") as fh:
            data = base64.b64encode(fh.read()).decode("ascii")
        mime = mimetypes.guess_type(path)[0] or "image/png"
        return {"name": name, "kind": "image", "mime": mime, "data": data, "bytes": size}

    if ext == ".pdf":
        text = _read_pdf(path)
    elif ext in OFFICE_EXTENSIONS:
        text = _read_office(path)
    else:
        text = _read_text_file(path)

    text = text.replace("\r\n", "\n").strip("\n")
    text, truncated = _truncate(text)
    return {
        "name": name,
        "kind": "text",
        "text": text,
        "chars": len(text),
        "truncated": truncated,
    }


def estimate_tokens(text: str) -> int:
    """Rough token count (about 3.5 characters per token for code and prose)."""
    return int(len(text) / 3.5) + 1


def _escape_attr(value: str) -> str:
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def message_text_for_model(content: str, attachments: List[Dict[str, Any]]) -> str:
    """The user's text followed by the content of every text attachment."""
    parts = []
    for att in attachments or []:
        if att.get("kind") != "text":
            continue
        note = " truncated=\"true\"" if att.get("truncated") else ""
        parts.append(f"<file name=\"{_escape_attr(att.get('name', ''))}\"{note}>\n{att.get('text', '')}\n</file>")
    if not parts:
        return content
    files = "\n\n".join(parts)
    if content.strip():
        return f"{content}\n\n{files}"
    return files


def build_api_messages(
    provider: str, system_prompt: str, messages: List[Any]
) -> List[Dict[str, Any]]:
    """Messages in the format of the provider: "ollama" or OpenAI-compatible."""
    api: List[Dict[str, Any]] = []
    if system_prompt.strip():
        api.append({"role": "system", "content": system_prompt.strip()})
    for m in messages:
        attachments = getattr(m, "attachments", None) or []
        text = message_text_for_model(m.content, attachments)
        images = [a for a in attachments if a.get("kind") == "image" and a.get("data")]
        if not images:
            api.append({"role": m.role, "content": text})
        elif provider == "ollama":
            api.append({"role": m.role, "content": text, "images": [a["data"] for a in images]})
        else:
            content: List[Dict[str, Any]] = []
            if text:
                content.append({"type": "text", "text": text})
            for a in images:
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{a.get('mime', 'image/png')};base64,{a['data']}"},
                    }
                )
            api.append({"role": m.role, "content": content})
    return api


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"
