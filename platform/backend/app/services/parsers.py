"""Document parsers: local (pypdf / python-docx / plain text) + Azure AI
Document Intelligence (prebuilt-layout, REST).

``DocumentParser.parse(data, filename)`` returns a list of
``{text, page_number, metadata}`` — one entry per page (page 1 for formats
without pages). The Azure parser polls the async analyze operation, extracts
paragraphs + tables in reading order with page citations, and falls back to
the local parser on any Azure failure (see ``parse_document`` / extraction
wiring); the fallback is recorded in the returned metadata.
"""
from __future__ import annotations

import io
import json
import logging
import time
from abc import ABC, abstractmethod

import httpx

from app.config import get_settings
from app.services.providers import ProviderNotConfigured

logger = logging.getLogger(__name__)
_sleep = time.sleep


class DocumentParser(ABC):
    name: str = "base"

    @abstractmethod
    def parse(self, data: bytes, filename: str) -> list[dict]: ...


def _page(text: str, page_number: int, metadata: dict | None = None) -> dict:
    return {"text": text, "page_number": page_number, "metadata": metadata or {}}


class LocalPDFParser(DocumentParser):
    name = "local_pdf"

    def parse(self, data: bytes, filename: str) -> list[dict]:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return [_page((p.extract_text() or ""), i + 1, {"filename": filename, "parser": self.name})
                for i, p in enumerate(reader.pages)]


class DOCXParser(DocumentParser):
    name = "docx"

    def parse(self, data: bytes, filename: str) -> list[dict]:
        from docx import Document as DocxDocument
        doc = DocxDocument(io.BytesIO(data))
        paras = [p.text for p in doc.paragraphs if p.text]
        tables = []
        for t in doc.tables:
            for row in t.rows:
                tables.append(" | ".join(c.text for c in row.cells))
        text = "\n\n".join(paras + tables)
        return [_page(text, 1, {"filename": filename, "parser": self.name,
                                "paragraphs": len(paras), "tables": len(doc.tables)})]


class TextParser(DocumentParser):
    name = "text"

    def parse(self, data: bytes, filename: str) -> list[dict]:
        return [_page(data.decode("utf-8", errors="replace"), 1,
                      {"filename": filename, "parser": self.name})]


class AzureDocumentIntelligenceParser(DocumentParser):
    """prebuilt-layout via REST. Polls the Operation-Location until
    ``succeeded`` (or timeout). Extracts paragraphs + tables per page."""
    name = "azure_di"
    api_version = "2024-11-30"

    def __init__(self, poll_interval_s: float = 1.0, max_polls: int = 60):
        s = get_settings()
        if not s.AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT or not s.AZURE_DOCUMENT_INTELLIGENCE_KEY:
            raise ProviderNotConfigured(
                "Document Intelligence not configured: set AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT / KEY")
        self.s = s
        self.poll_interval_s = poll_interval_s
        self.max_polls = max_polls
        self.last_operation_location: str | None = None

    def _headers(self, content_type: str = "application/json") -> dict:
        return {"Ocp-Apim-Subscription-Key": self.s.AZURE_DOCUMENT_INTELLIGENCE_KEY,
                "Content-Type": content_type}

    def parse(self, data: bytes, filename: str) -> list[dict]:
        base = self.s.AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT.rstrip("/")
        url = (f"{base}/documentintelligence/documentModels/prebuilt-layout:analyze"
               f"?api-version={self.s.AZURE_DOCUMENT_INTELLIGENCE_API_VERSION}")
        r = httpx.post(url, headers=self._headers("application/octet-stream"), content=data,
                       timeout=self.s.DI_TIMEOUT_S)
        r.raise_for_status()
        op = r.headers.get("Operation-Location") or r.headers.get("operation-location")
        if not op:
            raise ValueError("Document Intelligence did not return an Operation-Location")
        self.last_operation_location = op
        result = self._poll(op)
        return self._to_pages(result, filename)

    def _poll(self, operation_location: str) -> dict:
        for _ in range(self.max_polls):
            r = httpx.get(operation_location, headers=self._headers(), timeout=self.s.DI_TIMEOUT_S)
            r.raise_for_status()
            body = r.json()
            status = body.get("status")
            if status == "succeeded":
                return body.get("analyzeResult", {})
            if status == "failed":
                raise ValueError(f"Document Intelligence analysis failed: {json.dumps(body)[:300]}")
            _sleep(self.poll_interval_s)
        raise TimeoutError("Document Intelligence polling timed out")

    @staticmethod
    def _to_pages(result: dict, filename: str) -> list[dict]:
        pages: dict[int, list[str]] = {}
        for para in result.get("paragraphs", []):
            for span in para.get("spans", []) or []:
                pass
            # Paragraph text is in the page's content via offsets; use the
            # paragraph content directly when present.
            text = para.get("content", "")
            page_no = 1
            regions = para.get("boundingRegions") or []
            if regions:
                page_no = int(regions[0].get("pageNumber", 1))
            if text:
                pages.setdefault(page_no, []).append(text)
        for table in result.get("tables", []):
            page_no = 1
            regions = table.get("boundingRegions") or []
            if regions:
                page_no = int(regions[0].get("pageNumber", 1))
            rows: dict[int, list[str]] = {}
            for cell in table.get("cells", []):
                rows.setdefault(int(cell.get("rowIndex", 0)), []).append(cell.get("content", ""))
            for row in sorted(rows):
                pages.setdefault(page_no, []).append(" | ".join(rows[row]))
        if not pages and result.get("content"):
            return [_page(result["content"], 1, {"filename": filename, "parser": "azure_di"})]
        out = []
        for page_no in sorted(pages):
            out.append(_page("\n".join(pages[page_no]), page_no,
                             {"filename": filename, "parser": "azure_di"}))
        return out

    def health_check(self) -> dict:
        # No cheap unauthenticated probe exists; report configured only.
        return {"configured": True, "reachable": None, "latency_ms": None, "error": None}


def get_parser(filename: str = "") -> DocumentParser:
    """Select by DOCUMENT_PARSER config; local parsers by file extension."""
    s = get_settings()
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if s.DOCUMENT_PARSER == "azure_di" and ext in (".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tiff"):
        return AzureDocumentIntelligenceParser()
    if ext == ".pdf":
        return LocalPDFParser()
    if ext == ".docx":
        return DOCXParser()
    return TextParser()


def parse_document(data: bytes, filename: str) -> list[dict]:
    """Parse with the configured parser; on Azure failure fall back to the
    local parser and record ``parser_fallback: "local"`` in metadata."""
    s = get_settings()
    try:
        return get_parser(filename).parse(data, filename)
    except Exception as e:
        if s.DOCUMENT_PARSER == "azure_di":
            logger.warning("Azure DI failed (%s); falling back to local parser", e)
            ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
            fallback = LocalPDFParser() if ext == ".pdf" else (DOCXParser() if ext == ".docx" else TextParser())
            pages = fallback.parse(data, filename)
            for p in pages:
                p["metadata"]["parser_fallback"] = "local"
                p["metadata"]["azure_di_error"] = f"{type(e).__name__}: {str(e)[:200]}"
            return pages
        raise
