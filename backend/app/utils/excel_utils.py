"""CSV and Excel (openpyxl) import/export helpers."""
import csv
import io
from typing import Any, Dict, List, Sequence

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


def _normalize_header(h: Any) -> str:
    return str(h or "").strip().lower().replace(" ", "_").replace("-", "_")


def parse_tabular_upload(filename: str, content: bytes) -> List[Dict[str, str]]:
    """Parse uploaded CSV or XLSX bytes into a list of normalized dict rows."""
    lower = (filename or "").lower()
    rows: List[Dict[str, str]] = []

    if lower.endswith(".xlsx") or lower.endswith(".xlsm"):
        wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        ws = wb.active
        iter_rows = ws.iter_rows(values_only=True)
        try:
            raw_headers = next(iter_rows)
        except StopIteration:
            return []
        headers = [_normalize_header(h) for h in raw_headers]
        for r in iter_rows:
            if not r or all(v is None or str(v).strip() == "" for v in r):
                continue
            item = {}
            for idx, h in enumerate(headers):
                if not h:
                    continue
                val = r[idx] if idx < len(r) else ""
                item[h] = "" if val is None else str(val).strip()
            rows.append(item)
        wb.close()
        return rows

    # CSV fallback (handles UTF-8 BOM)
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    for raw in reader:
        if not raw:
            continue
        item = {_normalize_header(k): (v.strip() if isinstance(v, str) else "") for k, v in raw.items() if k}
        if any(item.values()):
            rows.append(item)
    return rows


def build_excel_bytes(
    title: str,
    headers: Sequence[str],
    data_rows: Sequence[Sequence[Any]],
) -> bytes:
    """Build a styled Excel workbook and return bytes."""
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31] if title else "Report"

    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)

    ws.append(list(headers))
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in data_rows:
        ws.append(list(row))

    # Auto-fit column widths conservatively
    for col_idx, header in enumerate(headers, start=1):
        col_letter = ws.cell(row=1, column=col_idx).column_letter
        max_len = len(str(header))
        for row_idx in range(2, min(len(data_rows) + 2, 202)):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 48)

    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
