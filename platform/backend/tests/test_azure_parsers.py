"""Document Intelligence parser tests (mocked httpx) + local parsers."""
import io

import httpx
import pytest

from app.config import get_settings
from app.services import parsers
from app.services.extraction import extract_pages
from app.services.parsers import (
    AzureDocumentIntelligenceParser, DOCXParser, LocalPDFParser, TextParser,
    parse_document)
from app.services.providers import ProviderNotConfigured


class FakeResp:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=None, response=self)


@pytest.fixture
def di_env(monkeypatch):
    monkeypatch.setenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT", "https://example.cognitiveservices.azure.com")
    monkeypatch.setenv("AZURE_DOCUMENT_INTELLIGENCE_KEY", "fake-di-key")
    monkeypatch.setenv("DOCUMENT_PARSER", "azure_di")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_di_unconfigured_raises(monkeypatch):
    monkeypatch.delenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ProviderNotConfigured):
            AzureDocumentIntelligenceParser()
    finally:
        get_settings.cache_clear()


def test_di_parser_mocked_poll(monkeypatch, di_env):
    polls = {"n": 0}
    result = {"content": "full text",
              "paragraphs": [
                  {"content": "Page one text", "boundingRegions": [{"pageNumber": 1}]},
                  {"content": "Page two text", "boundingRegions": [{"pageNumber": 2}]},
              ],
              "tables": [{"boundingRegions": [{"pageNumber": 2}],
                          "cells": [{"rowIndex": 0, "content": "A"}, {"rowIndex": 0, "content": "B"},
                                    {"rowIndex": 1, "content": "1"}, {"rowIndex": 1, "content": "2"}]}]}

    def fake_post(url, headers=None, content=None, timeout=None):
        assert "prebuilt-layout:analyze" in url
        assert headers["Ocp-Apim-Subscription-Key"] == "fake-di-key"
        return FakeResp(202, {}, headers={"Operation-Location": "https://example/op/123"})
    def fake_get(url, headers=None, timeout=None):
        polls["n"] += 1
        if polls["n"] == 1:
            return FakeResp(200, {"status": "running"})
        return FakeResp(200, {"status": "succeeded", "analyzeResult": result})
    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "get", fake_get)
    pages = AzureDocumentIntelligenceParser(poll_interval_s=0).parse(b"%PDF-fake", "a.pdf")
    assert polls["n"] == 2
    assert [p["page_number"] for p in pages] == [1, 2]
    assert "Page one text" in pages[0]["text"]
    assert "A | B" in pages[1]["text"] and "1 | 2" in pages[1]["text"]
    assert pages[0]["metadata"]["parser"] == "azure_di"


def test_di_failure_falls_back_to_local(monkeypatch, di_env):
    monkeypatch.setattr(parsers, "_sleep", lambda s: None)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("down", request=None)))
    from pypdf import PdfWriter
    buf = io.BytesIO()
    w = PdfWriter(); w.add_blank_page(612, 792); w.write(buf)
    pages = parse_document(buf.getvalue(), "a.pdf")
    assert pages[0]["metadata"].get("parser_fallback") == "local"
    assert "azure_di_error" in pages[0]["metadata"]


def test_local_parsers():
    assert TextParser().parse(b"hello", "a.txt")[0]["text"] == "hello"
    from pypdf import PdfWriter
    buf = io.BytesIO()
    w = PdfWriter(); w.add_blank_page(612, 792); w.write(buf)
    assert LocalPDFParser().parse(buf.getvalue(), "a.pdf")[0]["page_number"] == 1
    from docx import Document
    buf = io.BytesIO()
    d = Document(); d.add_paragraph("Hello docx"); d.save(buf)
    assert "Hello docx" in DOCXParser().parse(buf.getvalue(), "a.docx")[0]["text"]


def test_extract_pages_local_default():
    pages = extract_pages(b"hello world", filename="a.txt")
    assert len(pages) == 1 and pages[0]["text"] == "hello world"
    assert pages[0]["page_number"] == 1
