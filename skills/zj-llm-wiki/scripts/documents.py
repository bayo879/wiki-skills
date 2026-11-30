"""Fast Office text extraction; legacy formats use installed converters only."""

from __future__ import annotations

import io
import posixpath
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from errors import WikiError


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
DOCX_SUFFIXES = {".docx", ".docm"}
PPTX_SUFFIXES = {".pptx", ".pptm"}
XLSX_SUFFIXES = {".xlsx", ".xlsm"}
LEGACY_FORMATS = {".ppt": ".pptx", ".doc": ".docx", ".xls": ".xlsx", ".rtf": ".docx"}
CONVERT_TIMEOUT = 45
MAX_XML_BYTES = 64_000_000


def _xml(archive, name):
    if archive.getinfo(name).file_size > MAX_XML_BYTES:
        raise ValueError(f"Office XML part is too large: {name}")
    return ET.fromstring(archive.read(name))


def _relationships(archive, part):
    parent, name = posixpath.split(part)
    rels = posixpath.join(parent, "_rels", name + ".rels")
    if rels not in archive.namelist():
        return {}
    result = {}
    for rel in _xml(archive, rels):
        if rel.get("TargetMode") == "External":
            continue
        target = rel.get("Target", "")
        resolved = posixpath.normpath(
            target.lstrip("/") if target.startswith("/") else posixpath.join(parent, target)
        )
        if resolved.startswith("../"):
            continue
        result[rel.get("Id")] = (resolved, rel.get("Type", "").rsplit("/", 1)[-1])
    return result


def _paragraph_text(element, ns):
    parts = []
    for node in element.iter():
        if node.tag == ns + "t":
            parts.append(node.text or "")
        elif node.tag == ns + "tab":
            parts.append("\t")
        elif node.tag in {ns + "br", ns + "cr"}:
            parts.append("\n")
    return "".join(parts)


def _word_blocks(element):
    for child in element:
        if child.tag == W + "p":
            yield _paragraph_text(child, W)
        elif child.tag == W + "tbl":
            for row in child.findall(W + "tr"):
                yield "\t".join(
                    " / ".join(_word_blocks(cell)).strip()
                    for cell in row.findall(W + "tc")
                )
        else:
            yield from _word_blocks(child)


def docx_to_text(path, data=None):
    with zipfile.ZipFile(io.BytesIO(data) if data is not None else path) as archive:
        parts = ["\n".join(_word_blocks(_xml(archive, "word/document.xml")))]
        names = archive.namelist()
        for name in sorted(names):
            if name.startswith(("word/header", "word/footer")) and name.endswith(".xml"):
                parts.append("\n".join(_word_blocks(_xml(archive, name))))
        for name in ("word/footnotes.xml", "word/endnotes.xml"):
            if name not in names:
                continue
            for note in _xml(archive, name):
                if note.get(W + "type") not in {"separator", "continuationSeparator"}:
                    parts.append("\n".join(_word_blocks(note)))
        return "\n\n".join(part.strip() for part in parts if part.strip())


def _drawing_text(element):
    for child in element:
        if child.tag == A + "tr":
            yield "\t".join(
                " / ".join(_drawing_text(cell)).strip()
                for cell in child.findall(A + "tc")
            )
        elif child.tag == A + "p":
            yield _paragraph_text(child, A)
        else:
            yield from _drawing_text(child)


def pptx_to_text(path, data=None):
    with zipfile.ZipFile(io.BytesIO(data) if data is not None else path) as archive:
        presentation = _xml(archive, "ppt/presentation.xml")
        rels = _relationships(archive, "ppt/presentation.xml")
        slides = []
        for number, slide in enumerate(presentation.iter(P + "sldId"), 1):
            part = rels[slide.get(R + "id")][0]
            body = "\n".join(_drawing_text(_xml(archive, part))).strip()
            notes = []
            for target, kind in _relationships(archive, part).values():
                if kind != "notesSlide":
                    continue
                for shape in _xml(archive, target).iter(P + "sp"):
                    placeholder = shape.find(".//" + P + "ph")
                    if placeholder is not None and placeholder.get("type") in {
                        "sldImg", "sldNum", "hdr", "ftr", "dt",
                    }:
                        continue
                    note = "\n".join(_drawing_text(shape)).strip()
                    if note:
                        notes.append(note)
            if body or notes:
                content = f"## Slide {number}\n\n{body}"
                if notes:
                    content += "\n\n### Notes\n\n" + "\n".join(notes)
                slides.append(content.rstrip())
        return "\n\n".join(slides)


def xlsx_to_text(path, data=None):
    with zipfile.ZipFile(io.BytesIO(data) if data is not None else path) as archive:
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = [
                "".join(node.text or "" for node in item.iter(S + "t"))
                for item in _xml(archive, "xl/sharedStrings.xml")
            ]
        workbook = _xml(archive, "xl/workbook.xml")
        rels = _relationships(archive, "xl/workbook.xml")
        sheets = []
        for sheet in workbook.iter(S + "sheet"):
            rows = []
            part = rels[sheet.get(R + "id")][0]
            for row in _xml(archive, part).iter(S + "row"):
                cells = []
                for cell in row.findall(S + "c"):
                    value = cell.findtext(S + "v", "")
                    kind = cell.get("t")
                    if kind == "s" and value:
                        value = strings[int(value)]
                    elif kind == "inlineStr":
                        value = "".join(node.text or "" for node in cell.iter(S + "t"))
                    elif kind == "b" and value:
                        value = "TRUE" if value == "1" else "FALSE"
                    formula = cell.findtext(S + "f", "")
                    if not value and formula:
                        value = "=" + formula
                    if value:
                        cells.append(f"{cell.get('r', '?')}: {value}")
                if cells:
                    rows.append("\t".join(cells))
            if rows:
                sheets.append(f"## {sheet.get('name', 'Sheet')}\n\n" + "\n".join(rows))
        return "\n\n".join(sheets)


def legacy_to_text(path, *, temp_dir, office_tool=None):
    suffix = path.suffix.lower()
    direct = {".ppt": "catppt", ".doc": "antiword"}.get(suffix)
    tool = shutil.which(direct) if direct else None
    if tool:
        try:
            completed = subprocess.run(
                [tool, str(path.resolve())], capture_output=True,
                timeout=CONVERT_TIMEOUT, check=False,
            )
        except (subprocess.TimeoutExpired, OSError):
            completed = None
        if completed is not None and completed.returncode == 0:
            text = completed.stdout.decode("utf-8", "replace")
            if text.strip():
                return text.strip(), direct
    tool = office_tool or shutil.which("soffice") or shutil.which("libreoffice")
    if not tool:
        return "", ""
    parent = Path(temp_dir).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="office-", dir=parent) as directory:
        directory = Path(directory)
        extension = LEGACY_FORMATS[suffix]
        try:
            completed = subprocess.run(
                [tool, "-env:UserInstallation=" + (directory / "profile").as_uri(),
                 "--headless", "--convert-to", extension.lstrip("."),
                 "--outdir", str(directory), str(path.resolve())],
                capture_output=True, timeout=CONVERT_TIMEOUT, check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise WikiError(
                "E_PARSE", f"Office conversion exceeded {CONVERT_TIMEOUT}s: {path.name}",
                "convert this file to PPTX, DOCX or XLSX before ingesting it again", 1,
            ) from error
        output = directory / (path.stem + extension)
        if completed.returncode or not output.is_file():
            detail = completed.stderr.decode("utf-8", "replace").strip()[:300]
            raise WikiError(
                "E_PARSE", f"Office conversion failed: {path.name}; {detail}",
                "check the LibreOffice installation, or save the file in a modern Office format", 1,
            )
        parser = {".pptx": pptx_to_text, ".docx": docx_to_text, ".xlsx": xlsx_to_text}[extension]
        return parser(output), "libreoffice" + extension
