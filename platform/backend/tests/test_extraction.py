import io
import pytest
from app.services.extraction import extract_text, sanitize_filename


def test_txt():
    text, pages, _ = extract_text(b"hello world", filename="a.txt")
    assert text == "hello world" and pages == 1


def test_json():
    text, _, _ = extract_text(b'{"a": 1}', filename="a.json")
    assert '"a": 1' in text


def test_csv():
    text, _, meta = extract_text(b"a,b\n1,2\n", filename="a.csv")
    assert meta["rows"] == 2


def test_docx():
    from docx import Document
    buf = io.BytesIO()
    d = Document(); d.add_paragraph("Hello docx"); d.save(buf)
    text, _, _ = extract_text(buf.getvalue(), filename="a.docx")
    assert "Hello docx" in text


def test_pdf():
    from pypdf import PdfWriter
    buf = io.BytesIO()
    w = PdfWriter(); w.add_blank_page(612, 792); w.write(buf)
    text, pages, _ = extract_text(buf.getvalue(), filename="a.pdf")
    assert pages == 1


def test_reject_type():
    with pytest.raises(ValueError, match="Unsupported"):
        extract_text(b"x", filename="a.exe")


def test_sanitize():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("my file!.txt") == "my_file_.txt"
