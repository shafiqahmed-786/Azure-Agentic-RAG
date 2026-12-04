"""Text extraction from uploads. Never writes uploads outside UPLOAD_DIR; sanitizes filenames."""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import PurePosixPath

from app.config import get_settings

ALLOWED = {
    ".txt": "text/plain", ".md": "text/markdown", ".json": "application/json",
    ".csv": "text/csv", ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def sanitize_filename(name: str) -> str:
    base = PurePosixPath(name).name
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return base or "upload.bin"


def extract_pages(data: bytes, content_type: str = "", filename: str = "upload.txt") -> list[dict]:
    """Page-aware extraction via app.services.parsers (DI when configured,
    local fallback on Azure failure — see parsers.parse_document). Returns
    [{text, page_number, metadata}]. Falls back to extract_text for formats
    the parsers do not cover (json/csv)."""
    from app.services.parsers import parse_document
    safe = sanitize_filename(filename)
    ext = "." + safe.rsplit(".", 1)[-1].lower() if "." in safe else ""
    if ext in (".json", ".csv", ".txt", ".md"):
        text, pages, meta = extract_text(data, content_type, filename)
        return [{"text": text, "page_number": 1, "metadata": meta}]
    return parse_document(data, filename)


def extract_text(data: bytes, content_type: str = "", filename: str = "upload.txt") -> tuple[str, int, dict]:
    """Return (text, page_count, metadata). Raises ValueError for bad type/size."""
    settings = get_settings()
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"File exceeds MAX_UPLOAD_MB={settings.MAX_UPLOAD_MB}")
    safe = sanitize_filename(filename)
    ext = "." + safe.rsplit(".", 1)[-1].lower() if "." in safe else ""
    if ext not in ALLOWED:
        raise ValueError(f"Unsupported file type: {ext or '(none)'} — allowed: {sorted(ALLOWED)}")
    if ext in (".txt", ".md"):
        return data.decode("utf-8", errors="replace"), 1, {"filename": safe, "content_type": content_type}
    if ext == ".json":
        obj = json.loads(data.decode("utf-8"))
        return json.dumps(obj, indent=2, ensure_ascii=False), 1, {"filename": safe}
    if ext == ".csv":
        text = data.decode("utf-8", errors="replace")
        rows = list(csv.reader(io.StringIO(text)))
        return text, 1, {"filename": safe, "rows": len(rows)}
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        pages = [(p.extract_text() or "") for p in reader.pages]
        return "\n\n".join(pages), len(pages), {"filename": safe, "pages": len(pages)}
    if ext == ".docx":
        from docx import Document as DocxDocument
        doc = DocxDocument(io.BytesIO(data))
        paras = [p.text for p in doc.paragraphs if p.text]
        return "\n\n".join(paras), 1, {"filename": safe, "paragraphs": len(paras)}
    raise ValueError(f"Unsupported file type: {ext}")
