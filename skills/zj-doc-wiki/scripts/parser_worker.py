"""Text-only parser subprocess for workspace-local optional Python packages."""

from __future__ import annotations

import io
import sys


def extract(backend, data):
    if backend == "pymupdf":
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.needs_pass:
                raise ValueError("PDF is encrypted; provide an unlocked copy")
            return "\n\n".join(page.get_text(sort=True) for page in document)
    if backend == "pypdf":
        from pypdf import PdfReader

        document = PdfReader(io.BytesIO(data))
        if document.is_encrypted and not document.decrypt(""):
            raise ValueError("PDF is encrypted; provide an unlocked copy")
        return "\n\n".join(page.extract_text() or "" for page in document.pages)
    if backend == "xlrd":
        import xlrd

        document = xlrd.open_workbook(file_contents=data, on_demand=True)
        try:
            sheets = []
            for sheet in document.sheets():
                rows = []
                for row in range(sheet.nrows):
                    cells = []
                    for col in range(sheet.ncols):
                        cell = sheet.cell(row, col)
                        if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                            continue
                        number, letters = col + 1, ""
                        while number:
                            number, digit = divmod(number - 1, 26)
                            letters = chr(65 + digit) + letters
                        value = ("TRUE" if cell.value else "FALSE") if cell.ctype == xlrd.XL_CELL_BOOLEAN else str(cell.value)
                        cells.append(f"{letters}{row + 1}: {value}")
                    if cells:
                        rows.append("\t".join(cells))
                if rows:
                    sheets.append(f"## {sheet.name}\n\n" + "\n".join(rows))
                document.unload_sheet(sheet.name)
            return "\n\n".join(sheets)
        finally:
            document.release_resources()
    if backend == "striprtf":
        from striprtf.striprtf import rtf_to_text

        return rtf_to_text(data.decode("latin-1"), errors="replace")
    raise ValueError(f"unknown backend: {backend}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        text = extract(sys.argv[1], sys.stdin.buffer.read())
    except Exception as error:
        sys.stderr.write(f"{type(error).__name__}: {error}\n")
        return 1
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
