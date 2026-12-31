"""Pure-Python PDF and Excel (.xlsx) export utilities for timetables."""

import io
from xml.sax.saxutils import escape
import zipfile
from typing import List, Tuple


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def generate_timetable_pdf(
    title: str,
    subtitle: str,
    headers: List[str],
    rows: List[List[str]],
) -> bytes:
    """Generate a clean, valid PDF 1.4 document containing the timetable."""
    lines: List[str] = []
    y = 760

    lines.append("BT")
    lines.append("/F1 16 Tf")
    lines.append(f"40 {y} Td")
    lines.append(f"({_pdf_escape(title)}) Tj")
    lines.append("ET")
    y -= 20

    lines.append("BT")
    lines.append("/F1 10 Tf")
    lines.append(f"40 {y} Td")
    lines.append(f"({_pdf_escape(subtitle)}) Tj")
    lines.append("ET")
    y -= 25

    col_widths = [72] + [82] * max(1, len(headers) - 1)
    # Header row
    x = 40
    lines.append("BT")
    lines.append("/F1 9 Tf")
    for idx, h in enumerate(headers):
        w = col_widths[idx] if idx < len(col_widths) else 80
        lines.append(f"1 0 0 1 {x} {y} Tm")
        lines.append(f"({_pdf_escape(str(h)[:14])}) Tj")
        x += w
    lines.append("ET")
    y -= 6
    lines.append(f"40 {y} m 560 {y} l S")
    y -= 14

    for row in rows:
        if y < 50:
            break
        x = 40
        lines.append("BT")
        lines.append("/F1 8 Tf")
        for idx, cell in enumerate(row):
            w = col_widths[idx] if idx < len(col_widths) else 80
            lines.append(f"1 0 0 1 {x} {y} Tm")
            lines.append(f"({_pdf_escape(str(cell)[:16])}) Tj")
            x += w
        lines.append("ET")
        y -= 16

    stream_data = "\n".join(lines).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("latin-1")
        + stream_data
        + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))

    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(pdf)


def _col_letter(idx: int) -> str:
    res = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        res = chr(65 + rem) + res
    return res


def generate_timetable_xlsx(
    title: str,
    headers: List[str],
    rows: List[List[str]],
) -> bytes:
    """Generate a valid .xlsx Excel workbook in memory."""
    all_rows = [[title], headers] + rows
    sheet_rows_xml = []
    for r_idx, row in enumerate(all_rows, start=1):
        cells_xml = []
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            safe_val = escape(str(val))
            cells_xml.append(
                f'<c r="{ref}" t="inlineStr"><is><t>{safe_val}</t></is></c>'
            )
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        "</worksheet>"
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )

    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Timetable" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )

    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()
