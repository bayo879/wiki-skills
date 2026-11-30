"""Pure text extraction for local text, HTML, PDF and Office documents."""
from __future__ import annotations

import importlib
import io
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

from documents import (
    DOCX_SUFFIXES, LEGACY_FORMATS, PPTX_SUFFIXES, XLSX_SUFFIXES,
    docx_to_text, legacy_to_text, pptx_to_text, xlsx_to_text,
)
from errors import WikiError


MAX_RAW_CHARS = 4_000_000


TEXT_SUFFIXES = {
    ".md", ".markdown", ".txt", ".rst", ".log", ".csv", ".tsv", ".yaml", ".yml",
    ".toml", ".ini", ".cfg", ".json", ".xml", ".sql", ".py", ".rs", ".js", ".ts",
    ".css", ".sh", ".java", ".go", ".rb", ".c", ".h", ".cpp",
}


HTML_SUFFIXES = {".html", ".htm"}


class _TextExtractor(HTMLParser):
    """Turn HTML into readable text: keep block boundaries, drop scripts."""

    BLOCK_TAGS = {
        "p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
        "section", "article", "header", "footer", "table", "blockquote", "pre",
    }
    SKIP_TAGS = {"script", "style", "noscript", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP_TAGS:
            self.depth += 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")
        elif tag == "td" or tag == "th":
            self.parts.append("\t")

    def handle_endtag(self, tag):
        if tag in self.SKIP_TAGS and self.depth > 0:
            self.depth -= 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.depth == 0:
            self.parts.append(data)


def decode_bytes(data):
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace"), "utf-8"


def html_to_text(data):
    _, encoding = decode_bytes(data)
    parser = _TextExtractor()
    parser.feed(data.decode(encoding, "replace"))
    parser.close()
    return re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()


def pdf_to_text(path, data=None):
    """Prefer native parsers; fall back to pypdf without running OCR."""
    errors = []
    try:
        pymupdf = importlib.import_module("pymupdf")
    except ImportError:
        pymupdf = None
    if pymupdf is not None:
        try:
            document = (pymupdf.open(stream=data, filetype="pdf")
                        if data is not None else pymupdf.open(path))
            with document:
                if document.needs_pass:
                    raise ValueError("PDF is encrypted; provide an unlocked copy")
                text = "\n\n".join(page.get_text(sort=True) for page in document).strip()
                return text, "pymupdf"
        except Exception as error:
            errors.append(str(error))
    tool = shutil.which("pdftotext")
    if tool:
        try:
            completed = subprocess.run(
                [tool, "-layout", "-enc", "UTF-8", "-q", str(path.resolve()), "-"],
                capture_output=True,
                timeout=45,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as error:
            errors.append(str(error))
            completed = None
        if completed is not None and completed.returncode == 0:
            text, _ = decode_bytes(completed.stdout)
            return text, "pdftotext"
        if completed is not None:
            errors.append(completed.stderr.decode("utf-8", "replace")[:300])
    try:
        from pypdf import PdfReader  # optional dependency
    except ImportError:
        PdfReader = None
    if PdfReader is not None:
        try:
            reader = PdfReader(io.BytesIO(data) if data is not None else str(path))
            if reader.is_encrypted and not reader.decrypt(""):
                raise ValueError("PDF is encrypted; provide an unlocked copy")
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages).strip()
            return text, "pypdf"
        except Exception as error:
            errors.append(str(error))
    if errors:
        raise WikiError(
            "E_PARSE", f"PDF parsing failed: {path.name}; {errors[-1]}",
            "check that the PDF opens normally and is not password protected", 1,
        )
    return "", ""


def unsupported_hint(path, parser=""):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return ("no text layer; use external OCR and ingest the searchable PDF"
                if parser else "install PyMuPDF (fast), pdftotext or pypdf for PDFs")
    if suffix in LEGACY_FORMATS:
        return "save as PPTX/DOCX/XLSX, or install LibreOffice; catppt/antiword also support PPT/DOC"
    if suffix in DOCX_SUFFIXES | PPTX_SUFFIXES | XLSX_SUFFIXES:
        return "no extractable text; image-only documents need external OCR"
    return "convert this file to a supported text, PDF or Office format"


def extract_text(path, data, *, temp_dir=None, dependencies=None):
    """Return (text, parser_name). Empty text means the file is unsupported."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text, parser = pdf_to_text(path, data)
        if not parser and dependencies is not None:
            return dependencies.parse_pdf(data)
        return text or "", parser
    if suffix in DOCX_SUFFIXES:
        return docx_to_text(path, data), "docx"
    if suffix in PPTX_SUFFIXES:
        return pptx_to_text(path, data), "pptx"
    if suffix in XLSX_SUFFIXES:
        return xlsx_to_text(path, data), "xlsx"
    if suffix in LEGACY_FORMATS:
        if temp_dir is None:
            raise ValueError("legacy Office extraction requires a workspace temp_dir")
        tool = dependencies.office_tool() if dependencies is not None else None
        text, parser = legacy_to_text(path, temp_dir=temp_dir, office_tool=tool)
        if parser or dependencies is None:
            return text, parser
        backend = {".xls": "xlrd", ".rtf": "striprtf"}.get(suffix)
        if backend:
            return dependencies.parse(backend, data), backend
        return legacy_to_text(path, temp_dir=temp_dir, office_tool=dependencies.ensure_office())
    if suffix in HTML_SUFFIXES:
        return html_to_text(data), "html"
    if suffix in TEXT_SUFFIXES or not suffix:
        text, _ = decode_bytes(data)
        return text, "text"
    return "", ""
