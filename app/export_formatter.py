"""Styling helpers for DataFlow's cleaned Excel exports.

This module formats the workbook created by pandas.to_excel without changing
cell values. Column widths and row heights are content-aware and capped so the
export is readable without creating extremely wide sheets.
"""
from __future__ import annotations

import math
import unicodedata
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# DataFlow spreadsheet palette: clear blue header and soft blue row banding.
HEADER_BLUE = "3977B8"
ACCENT_TEAL = "19A98C"
WHITE = "FFFFFF"
INK = "26364A"
ROW_ALT = "EAF3FB"
BORDER = "D6E3F0"


def _ascii_label(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _column_kind(header: Any) -> str:
    label = _ascii_label(header).replace("_", " ").replace("-", " ")
    compact = label.replace(" ", "")

    if any(token in compact for token in ("email", "e mail")):
        return "email"
    if any(token in compact for token in (
        "sodienthoai", "dienthoai", "phone", "mobile", "hotline", "sdt"
    )):
        return "phone"
    if any(token in compact for token in (
        "ngay", "date", "time", "thoigian", "createdat", "updatedat"
    )):
        return "date"
    if any(token in compact for token in (
        "mota", "description", "diachi", "address", "ghichu", "notes",
        "comment", "noidung", "detail", "remarks"
    )):
        return "long_text"
    if compact in {"id", "ma", "masp", "makh", "manv", "mahd", "code", "sku", "zipcode", "postalcode"} or compact.startswith("ma") or compact.endswith("id"):
        return "identifier"
    if any(token in compact for token in (
        "soluong", "quantity", "qty", "dongia", "gia", "price", "amount",
        "total", "tong", "doanhthu", "revenue", "count", "score", "number"
    )):
        return "numeric"
    if any(token in compact for token in ("ten", "name", "product", "sanpham", "khachhang", "customer")):
        return "name"
    return "general"


def _display_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y %H:%M" if value.time() != time.min else "%d/%m/%Y")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        if value.is_integer():
            return f"{int(value):,}"
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return str(value)


def _estimate_lines(value: Any, width: float) -> int:
    text = _display_text(value)
    if not text:
        return 1
    # A small safety factor accounts for Vietnamese diacritics and proportional fonts.
    usable_width = max(8, int((width - 2) * 0.88))
    parts = text.splitlines() or [text]
    line_count = sum(max(1, math.ceil(len(part) / usable_width)) for part in parts)
    # Allow up to five wrapped lines while keeping exceptionally long records bounded.
    return min(max(1, line_count), 5)


def _column_width(ws, column_index: int, max_row: int, kind: str) -> float:
    header = _display_text(ws.cell(1, column_index).value)
    max_chars = len(header)

    # Scan values to calculate a useful width. Width is always capped below;
    # long values wrap in the cell rather than forcing a huge column.
    for row_index in range(2, max_row + 1):
        value = ws.cell(row_index, column_index).value
        if value is None:
            continue
        for line in _display_text(value).splitlines() or [""]:
            max_chars = max(max_chars, len(line))

    if kind == "email":
        return float(max(26, min(38, max_chars + 3)))
    if kind == "phone":
        return float(max(17, min(20, max_chars + 3)))
    if kind == "date":
        return float(max(15, min(21, max_chars + 3)))
    if kind == "identifier":
        return float(max(14, min(21, max_chars + 3)))
    if kind == "numeric":
        return float(max(14, min(20, max_chars + 3)))
    if kind == "long_text":
        return float(max(28, min(42, max_chars + 2)))
    if kind == "name":
        # Product/person names need a little extra room so a normal name such
        # as "Dép đi trong nhà" does not wrap and make only that row taller.
        # The width is still capped to avoid excessively wide worksheets.
        return float(max(23, min(38, max_chars + 6)))
    return float(max(14, min(32, max_chars + 3)))


def format_cleaned_workbook(file_path: str | Path) -> None:
    """Apply readable, responsive styling to the first sheet in a cleaned XLSX.

    Cell values are preserved. Adds a styled header, subtle alternating rows,
    bounded content-aware column widths, wrapped text, filters, frozen header,
    print setup and consistent row heights.
    """
    path = Path(file_path)
    wb = load_workbook(path)
    try:
        ws = wb["Du lieu lam sach"] if "Du lieu lam sach" in wb.sheetnames else wb.active
        max_row = ws.max_row or 1
        max_col = ws.max_column or 1

        ws.sheet_view.showGridLines = False
        ws.sheet_view.zoomScale = 90
        ws.freeze_panes = "A2"
        ws.sheet_properties.tabColor = HEADER_BLUE
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.page_margins.left = 0.25
        ws.page_margins.right = 0.25
        ws.page_margins.top = 0.45
        ws.page_margins.bottom = 0.45
        ws.print_title_rows = "1:1"
        ws.print_area = f"A1:{get_column_letter(max_col)}{max_row}"
        ws.sheet_view.showRowColHeaders = True

        header_fill = PatternFill("solid", fgColor=HEADER_BLUE)
        header_font = Font(name="Aptos", size=11, bold=True, color=WHITE)
        body_font = Font(name="Aptos", size=10, color=INK)
        header_border = Border(bottom=Side(style="medium", color=ACCENT_TEAL))
        body_border = Border(bottom=Side(style="hair", color=BORDER))
        fill_white = PatternFill("solid", fgColor=WHITE)
        fill_alt = PatternFill("solid", fgColor=ROW_ALT)

        kinds: dict[int, str] = {}
        widths: dict[int, float] = {}
        for col_idx in range(1, max_col + 1):
            header = ws.cell(1, col_idx).value
            kind = _column_kind(header)
            kinds[col_idx] = kind
            widths[col_idx] = _column_width(ws, col_idx, max_row, kind)
            col_letter = get_column_letter(col_idx)
            ws.column_dimensions[col_letter].width = widths[col_idx]

            cell = ws.cell(1, col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = header_border

        ws.row_dimensions[1].height = 32

        for row_idx in range(2, max_row + 1):
            row_fill = fill_alt if row_idx % 2 == 0 else fill_white
            row_lines = 1
            for col_idx in range(1, max_col + 1):
                cell = ws.cell(row_idx, col_idx)
                cell.fill = row_fill
                cell.font = body_font
                cell.border = body_border
                cell.alignment = Alignment(vertical="center", wrap_text=True)

                value = cell.value
                kind = kinds[col_idx]

                # Pandas interprets strings beginning with '=' as formulas
                # when writing XLSX. They are user data, never executable code.
                # Force any formula-typed cell back to a literal string.
                if cell.data_type == "f":
                    cell.data_type = "s"
                    value = cell.value

                if value is None:
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
                elif isinstance(value, (datetime, date)):
                    cell.number_format = "dd/mm/yyyy" if not isinstance(value, datetime) or value.time() == time.min else "dd/mm/yyyy hh:mm"
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    if kind in {"phone", "identifier"}:
                        # Avoid thousands separators in phone numbers and numeric IDs.
                        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
                        cell.number_format = "0"
                    else:
                        cell.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True, indent=1)
                        cell.number_format = "#,##0.##"
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)

                row_lines = max(row_lines, _estimate_lines(value, widths[col_idx]))

            # Give ordinary rows comfortable breathing room; increase height only
            # when wrapped/multi-line content requires it.
            ws.row_dimensions[row_idx].height = min(78, max(25, 18 * row_lines))

        # Numeric-like headings get consistent whole-number display when values are integers.
        for col_idx, kind in kinds.items():
            if kind == "numeric":
                for row_idx in range(2, max_row + 1):
                    cell = ws.cell(row_idx, col_idx)
                    if isinstance(cell.value, int) and not isinstance(cell.value, bool):
                        cell.number_format = "#,##0"
                    elif isinstance(cell.value, float) and cell.value.is_integer():
                        cell.number_format = "#,##0"

        if max_row >= 1 and max_col >= 1:
            ws.auto_filter.ref = f"A1:{get_column_letter(max_col)}{max_row}" if max_row > 1 else None

        wb.properties.title = "DataFlow - Du lieu da lam sach"
        wb.properties.subject = "Du lieu sau khi ap dung cac quy tac lam sach"
        wb.properties.creator = "DataFlow"
        wb.save(path)
    finally:
        wb.close()
