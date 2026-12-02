"""Tạo báo cáo Excel nhiều trang cho DataFlow.

Báo cáo gồm tổng quan, bảng tổng hợp có biểu đồ, dữ liệu nguồn,
chi tiết chất lượng dữ liệu và ghi chú phân tích.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import textwrap
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.analyzer import is_missing_value

# DataFlow blue-white palette, shared with the cleaned Excel export.
HEADER_BLUE = "3977B8"
ACCENT_TEAL = "19A98C"
SECTION_BLUE = "1F4E78"  # Darker blue for primary overview section bands
WHITE = "FFFFFF"
DARK = "26364A"
MUTED = "64748B"
ROW_ALT = "EAF3FB"
PALE_BLUE = "F2F7FC"
LIGHT_GREY = "F7FAFD"
BORDER = "D6E3F0"
NAVY = HEADER_BLUE
BLUE = ROW_ALT
TEAL = ACCENT_TEAL
MAX_EXCEL_ROWS = 1_048_576
MAX_MISSING_DETAILS = 2000
MAX_DUPLICATE_DETAILS = 1000


def _clean_value(value: Any) -> Any:
    """Convert Pandas/Numpy missing and scalar values into Excel-safe values."""
    if value is None:
        return None
    try:
        missing = pd.isna(value)
        if isinstance(missing, (bool,)) and missing:
            return None
        if not isinstance(missing, (bool,)) and bool(missing):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (ValueError, TypeError):
            pass
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.to_pydatetime() if isinstance(value, pd.Timestamp) else value
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _set_cell(ws, row: int, column: int, value: Any):
    """Write a cell while forcing user-supplied strings to remain text.

    This also prevents strings beginning with '=' from becoming Excel formulas.
    """
    value = _clean_value(value)
    cell = ws.cell(row=row, column=column, value=value)
    if isinstance(value, str):
        cell.data_type = "s"
        cell.number_format = "@"
    return cell


def _write_table(ws, start_row: int, headers: list[str], rows: list[list[Any]]) -> tuple[int, int]:
    """Write a consistently styled blue/white table.

    Body cells wrap text and share one vertical alignment. Row heights are
    recalculated after the caller sets final column widths.
    """
    for column, header in enumerate(headers, start=1):
        cell = _set_cell(ws, start_row, column, header)
        cell.font = Font(name="Aptos", bold=True, color=WHITE, size=10)
        cell.fill = PatternFill("solid", fgColor=HEADER_BLUE)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(bottom=Side(style="medium", color=ACCENT_TEAL))
    ws.row_dimensions[start_row].height = 34

    table_end_col = max(1, len(headers))
    for row_index, values in enumerate(rows, start=start_row + 1):
        stripe = ROW_ALT if (row_index - start_row) % 2 == 0 else WHITE
        for column in range(1, table_end_col + 1):
            value = values[column - 1] if column <= len(values) else None
            cell = _set_cell(ws, row_index, column, value)
            cell.font = Font(name="Aptos", color=DARK, size=10)
            is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
            cell.alignment = Alignment(
                horizontal="right" if is_number else "left",
                vertical="center",
                wrap_text=True,
                indent=0 if is_number else 1,
            )
            cell.border = Border(bottom=Side(style="thin", color=BORDER))
            cell.fill = PatternFill("solid", fgColor=stripe)
        ws.row_dimensions[row_index].height = 26
    return start_row + len(rows), table_end_col


def _wrapped_line_count(value: Any, width: float) -> int:
    """Estimate wrapped Excel lines using the configured column width."""
    if value is None:
        return 1
    text = str(value)
    if not text:
        return 1
    usable_width = max(8, int(max(8, width) * 0.94))
    count = 0
    for paragraph in text.splitlines() or [""]:
        wrapped = textwrap.wrap(
            paragraph,
            width=usable_width,
            break_long_words=True,
            break_on_hyphens=True,
        )
        count += max(1, len(wrapped))
    return max(1, count)


def _apply_table_row_heights(
    ws,
    start_row: int,
    end_row: int,
    start_col: int,
    end_col: int,
    *,
    merged_widths: dict[int, float] | None = None,
    min_height: float = 25,
    max_height: float = 120,
) -> None:
    """Wrap table values and size each row from actual column widths."""
    merged_widths = merged_widths or {}
    for row in range(start_row, end_row + 1):
        max_lines = 1
        for column in range(start_col, end_col + 1):
            cell = ws.cell(row, column)
            if cell.__class__.__name__ == "MergedCell":
                continue
            width = merged_widths.get(
                column,
                ws.column_dimensions[get_column_letter(column)].width or 13,
            )
            value = cell.value
            if value is not None:
                max_lines = max(max_lines, _wrapped_line_count(value, width))
                if isinstance(value, str):
                    cell.alignment = Alignment(
                        horizontal="left",
                        vertical="center",
                        wrap_text=True,
                        indent=1,
                    )
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    cell.alignment = Alignment(horizontal="right", vertical="center")
        ws.row_dimensions[row].height = min(max_height, max(min_height, 8 + max_lines * 15))


def _style_overview_row(
    ws,
    row: int,
    label: str,
    value: Any,
    *,
    section_index: int,
    merge_value: bool = False,
    numeric: bool = False,
) -> None:
    """Style a key/value row with full-width zebra fill and aligned baselines."""
    stripe = ROW_ALT if section_index % 2 == 0 else WHITE
    bottom = Side(style="thin", color=BORDER)
    for column in range(1, 7):
        cell = ws.cell(row, column)
        cell.fill = PatternFill("solid", fgColor=stripe)
        cell.border = Border(bottom=bottom)

    label_cell = _set_cell(ws, row, 1, label)
    label_cell.font = Font(name="Aptos", bold=True, color=NAVY, size=10)
    label_cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1)

    value_cell = _set_cell(ws, row, 2, value)
    value_cell.font = Font(name="Aptos", color=DARK, size=10)
    if merge_value:
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=6)
        for column in range(2, 7):
            merged_cell = ws.cell(row, column)
            merged_cell.fill = PatternFill("solid", fgColor=stripe)
            merged_cell.border = Border(bottom=bottom)
        width = sum((ws.column_dimensions[get_column_letter(c)].width or 15) for c in range(2, 7))
        value_cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1)
        lines = _wrapped_line_count(value, width)
        ws.row_dimensions[row].height = min(105, max(28, 9 + lines * 16))
    else:
        value_cell.alignment = Alignment(
            horizontal="right" if numeric else "left",
            vertical="top",
            wrap_text=True,
            indent=0 if numeric else 1,
        )
        if numeric:
            value_cell.number_format = "#,##0"
        ws.row_dimensions[row].height = 27


def _fit_columns(ws, minimum: int = 12, maximum: int = 48):
    for column_cells in ws.columns:
        column_letter = get_column_letter(column_cells[0].column)
        max_length = 0
        for cell in column_cells[:250]:
            if cell.value is not None:
                max_length = max(max_length, len(str(cell.value)))
        ws.column_dimensions[column_letter].width = max(minimum, min(maximum, max_length + 2))


def _style_sheet(ws, freeze: str = "A2", filter_range: bool = True):
    ws.sheet_view.showGridLines = False
    if freeze:
        ws.freeze_panes = freeze
    if filter_range and ws.max_row >= 2 and ws.max_column >= 1:
        ws.auto_filter.ref = ws.dimensions
    _fit_columns(ws)


def _title(ws, title: str, subtitle: str, last_column: int = 6):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_column)
    cell = ws.cell(1, 1, title)
    cell.font = Font(name="Aptos Display", size=19, bold=True, color=WHITE)
    cell.fill = PatternFill("solid", fgColor=HEADER_BLUE)
    cell.border = Border(bottom=Side(style="medium", color=ACCENT_TEAL))
    cell.alignment = Alignment(vertical="center", horizontal="left", wrap_text=True)
    ws.row_dimensions[1].height = 40

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=last_column)
    subtitle_cell = ws.cell(2, 1, subtitle)
    subtitle_cell.font = Font(name="Aptos", size=10, italic=True, color=MUTED)
    subtitle_cell.fill = PatternFill("solid", fgColor=LIGHT_GREY)
    subtitle_cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[2].height = 30
    ws.sheet_view.showGridLines = False


def _section_heading(
    ws,
    row: int,
    title: str,
    last_column: int = 2,
    *,
    prominent: bool = False,
    medium: bool = False,
):
    """Create a section band with dark, medium-blue or pale-blue emphasis.

    ``medium`` uses the regular DataFlow table blue (#3977B8) with white text.
    It is lighter than the deep navy guide-table header (#1F4E78), so the
    overview bands remain prominent without overpowering the page.
    """
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last_column)
    if prominent:
        fill_color, font_color = SECTION_BLUE, WHITE
    elif medium:
        fill_color, font_color = HEADER_BLUE, WHITE
    else:
        fill_color, font_color = ROW_ALT, HEADER_BLUE
    emphasized = prominent or medium
    bottom_style = "medium" if emphasized else "thin"

    # Apply fill across the complete merged width so the band stays continuous
    # in Excel, LibreOffice and PDF exports.
    for column in range(1, last_column + 1):
        band_cell = ws.cell(row, column)
        band_cell.fill = PatternFill("solid", fgColor=fill_color)
        band_cell.border = Border(
            left=Side(style="medium", color=ACCENT_TEAL) if emphasized and column == 1 else Side(style=None),
            bottom=Side(style=bottom_style, color=ACCENT_TEAL if emphasized else BORDER),
        )

    cell = ws.cell(row, 1)
    cell.value = title
    cell.font = Font(name="Aptos", size=11, bold=True, color=font_color)
    cell.alignment = Alignment(vertical="center", horizontal="left")
    ws.row_dimensions[row].height = 27 if emphasized else 24


def _format_numeric_columns(ws, start_row: int, end_row: int, columns: list[int]):
    for row in range(start_row, end_row + 1):
        for column in columns:
            ws.cell(row, column).number_format = "#,##0"


def build_excel_report(
    output_path: Path,
    *,
    source_filename: str,
    dataframe: pd.DataFrame,
    aggregation: dict[str, Any],
    quality: dict[str, Any],
) -> None:
    """Create a styled Excel report with source data and computed summaries."""
    if len(dataframe) + 1 > MAX_EXCEL_ROWS:
        raise ValueError(
            "Tệp có quá nhiều dòng để đưa toàn bộ vào một trang Excel. "
            "Hãy giảm kích thước dữ liệu hoặc xuất dữ liệu nguồn thành tệp riêng."
        )

    generated_at = datetime.now().astimezone().strftime("%d/%m/%Y %H:%M")
    wb = Workbook()
    overview = wb.active
    overview.title = "Tong_quan"
    summary_ws = wb.create_sheet("Bang_tong_hop")
    source_ws = wb.create_sheet("Du_lieu_goc")
    quality_ws = wb.create_sheet("Chat_luong_du_lieu")
    guide_ws = wb.create_sheet("Goi_y_bao_cao")

    # Sheet 1: overview and key metrics
    _title(
        overview,
        "BÁO CÁO TỔNG HỢP VÀ CHẤT LƯỢNG DỮ LIỆU",
        "DataFlow  |  Xử lý, làm sạch, tổng hợp và trực quan hóa dữ liệu",
        6,
    )
    overview.column_dimensions["A"].width = 34
    for col in ("B", "C", "D", "E", "F"):
        overview.column_dimensions[col].width = 16

    _section_heading(overview, 4, "THÔNG TIN TỆP NGUỒN", 6, medium=True)
    overview_rows = [
        ["Tên tệp nguồn", source_filename, True, False],
        ["Thời điểm lập báo cáo", generated_at, True, False],
        ["Tổng số dòng dữ liệu", int(len(dataframe)), False, True],
        ["Tổng số cột dữ liệu", int(len(dataframe.columns)), False, True],
    ]
    for section_index, values in enumerate(overview_rows):
        row = 5 + section_index
        _style_overview_row(
            overview, row, values[0], values[1],
            section_index=section_index,
            merge_value=values[2],
            numeric=values[3],
        )

    _section_heading(overview, 10, "CHỈ SỐ CHẤT LƯỢNG DỮ LIỆU", 6, medium=True)
    quality_rows = [
        ["Ô thiếu", int(quality.get("missing", {}).get("total_missing_cells", 0))],
        ["Dòng thuộc nhóm trùng lặp", int(quality.get("duplicates", {}).get("duplicate_rows_count", 0))],
        ["Bản sao dư thừa nếu giữ dòng đầu", int(quality.get("duplicates", {}).get("duplicate_excess_count", 0))],
        ["Ô sai định dạng", int(quality.get("invalid", {}).get("total_invalid_cells", 0))],
        ["Số cột có quy tắc kiểm tra", len(quality.get("invalid", {}).get("checked_columns", []))],
    ]
    for section_index, values in enumerate(quality_rows):
        _style_overview_row(
            overview, 11 + section_index, values[0], values[1],
            section_index=section_index, numeric=True,
        )

    _section_heading(overview, 18, "THIẾT LẬP TỔNG HỢP", 6, medium=True)
    aggregation_name = {
        "count": "Đếm số dòng trong mỗi nhóm",
        "sum": "Tính tổng cột số",
        "mean": "Tính trung bình cột số",
    }.get(aggregation.get("aggregation"), str(aggregation.get("aggregation")))
    aggregate_rows = [
        ["Cột nhóm", aggregation.get("group_by", ""), True, False],
        ["Phép tính", aggregation_name, True, False],
        ["Cột được tính", aggregation.get("value_column") or "Không áp dụng (đếm dòng)", True, False],
        ["Tổng số nhóm tìm thấy", int(aggregation.get("total_groups", 0)), False, True],
        ["Số nhóm đưa vào bảng", int(len(aggregation.get("data", []))), False, True],
        ["Số ô số không tính được/bị bỏ qua", int(aggregation.get("excluded_values", 0)), False, True],
    ]
    for section_index, values in enumerate(aggregate_rows):
        _style_overview_row(
            overview, 19 + section_index, values[0], values[1],
            section_index=section_index,
            merge_value=values[2],
            numeric=values[3],
        )

    _section_heading(overview, 27, "TÓM TẮT PHÂN TÍCH", 6, medium=True)
    if aggregation.get("data"):
        top_item = aggregation["data"][0]
        top_text = (
            f"Trong phép tổng hợp {aggregation_name.lower()}, nhóm '{top_item.get('group')}' "
            f"có kết quả lớn nhất trong các nhóm được trình bày: {top_item.get('value')}."
        )
    else:
        top_text = "Không có nhóm dữ liệu đủ điều kiện để trình bày kết quả tổng hợp."
    narrative_rows = [
        ["Mục tiêu", f"Tổng hợp dữ liệu của tệp '{source_filename}' theo cột '{aggregation.get('group_by', '')}'."],
        ["Phương pháp", f"Hệ thống sử dụng Pandas để nhóm dữ liệu và thực hiện phép tính: {aggregation_name.lower()}."],
        ["Kết quả", f"Tệp có {len(dataframe)} dòng và {len(dataframe.columns)} cột; phát hiện {quality.get('missing', {}).get('total_missing_cells', 0)} ô thiếu, {quality.get('duplicates', {}).get('duplicate_excess_count', 0)} bản sao dư thừa và {quality.get('invalid', {}).get('total_invalid_cells', 0)} ô sai định dạng."],
        ["Nhận xét tự động", top_text],
        ["Giới hạn", "Bảng tổng hợp liệt kê số nhóm theo lựa chọn Top N; toàn bộ dữ liệu nguồn được lưu riêng trong trang Du_lieu_goc. Quy tắc sai định dạng được suy ra từ tên cột và cần được kiểm tra khi áp dụng cho dữ liệu thực tế."],
    ]
    for section_index, values in enumerate(narrative_rows):
        _style_overview_row(
            overview, 28 + section_index, values[0], values[1],
            section_index=section_index,
            merge_value=True,
        )

    overview.freeze_panes = "A4"

    # Sheet 2: aggregate table and native Excel bar chart
    group_col = str(aggregation.get("group_by", "Nhóm"))
    metric_label = str(aggregation.get("metric_label", "Giá trị"))
    _title(
        summary_ws,
        "BẢNG SỐ LIỆU TỔNG HỢP",
        f"Nhóm theo cột '{group_col}'  |  Phép tính: {aggregation_name}  |  Cột giá trị: {aggregation.get('value_column') or 'Số dòng'}  |  Theo cấu hình Top N.",
        10,
    )
    aggregate_rows_for_sheet = []
    for item in aggregation.get("data", []):
        aggregate_rows_for_sheet.append([
            item.get("group"),
            item.get("value"),
            item.get("row_count"),
            item.get("valid_value_count"),
        ])
    last_aggregate_row, _ = _write_table(
        summary_ws,
        4,
        [group_col, metric_label, "Số dòng trong nhóm", "Số giá trị hợp lệ"],
        aggregate_rows_for_sheet,
    )
    metric_values = [item.get("value") for item in aggregation.get("data", []) if isinstance(item.get("value"), (int, float))]
    has_fractional_metric = any(not float(value).is_integer() for value in metric_values)
    metric_number_format = "#,##0.00" if has_fractional_metric else "#,##0"
    for row_index in range(5, max(5, last_aggregate_row) + 1):
        summary_ws.cell(row_index, 2).number_format = metric_number_format
        summary_ws.cell(row_index, 3).number_format = "#,##0"
        summary_ws.cell(row_index, 4).number_format = "#,##0"
    if aggregate_rows_for_sheet:
        numeric_exists = any(isinstance(item[1], (int, float)) for item in aggregate_rows_for_sheet)
        if numeric_exists:
            chart = BarChart()
            chart.type = "bar"
            chart.style = 10
            chart.title = f"{metric_label} theo {group_col}"
            chart.y_axis.title = group_col
            chart.x_axis.title = metric_label
            chart.height = 9.0
            chart.width = 17.5
            chart.varyColors = False
            data_ref = Reference(summary_ws, min_col=2, min_row=4, max_row=last_aggregate_row)
            cats_ref = Reference(summary_ws, min_col=1, min_row=5, max_row=last_aggregate_row)
            chart.add_data(data_ref, titles_from_data=True)
            chart.set_categories(cats_ref)
            chart.legend = None
            try:
                chart.series[0].graphicalProperties.solidFill = HEADER_BLUE
                chart.series[0].graphicalProperties.line.solidFill = ACCENT_TEAL
            except (AttributeError, IndexError, TypeError):
                pass
            summary_ws.add_chart(chart, "F4")
    else:
        _set_cell(summary_ws, 5, 1, "Không có nhóm dữ liệu để tổng hợp.")
    summary_ws.column_dimensions["A"].width = 28
    summary_ws.column_dimensions["B"].width = 19
    summary_ws.column_dimensions["C"].width = 23
    summary_ws.column_dimensions["D"].width = 22
    summary_ws.column_dimensions["E"].width = 3
    summary_ws.column_dimensions["F"].width = 13
    for col in ("G", "H", "I", "J"):
        summary_ws.column_dimensions[col].width = 12
    _apply_table_row_heights(summary_ws, 5, max(5, last_aggregate_row), 1, 4)
    summary_ws.freeze_panes = "A5"
    if aggregate_rows_for_sheet:
        summary_ws.auto_filter.ref = f"A4:D{last_aggregate_row}"

    # Sheet 3: the complete source dataset, unchanged
    _title(
        source_ws,
        "DỮ LIỆU NGUỒN",
        "Dữ liệu đầy đủ được đọc từ tệp tải lên; trang này không áp dụng các quy tắc làm sạch.",
        max(1, min(max(len(dataframe.columns), 1), 12)),
    )
    headers = [str(column) for column in dataframe.columns]
    data_rows = [[_clean_value(value) for value in row] for row in dataframe.itertuples(index=False, name=None)]
    source_last_row, source_col_count = _write_table(source_ws, 4, headers or ["Không có cột"], data_rows)
    source_ws.freeze_panes = "A5"
    if data_rows:
        source_ws.auto_filter.ref = f"A4:{get_column_letter(max(source_col_count, 1))}{source_last_row}"
    _fit_columns(source_ws, minimum=12, maximum=36)
    # Size columns intentionally: avoid squeezed values and excessively wide text columns.
    for column_index, column_name in enumerate(dataframe.columns, start=1):
        sample_values = [str(column_name)]
        for value in dataframe[column_name].head(250).tolist():
            if not is_missing_value(value):
                sample_values.append(str(value))
        max_length = max((len(value) for value in sample_values), default=12)
        width = max(13, min(34, int(max_length * 1.08) + 3))
        if "email" in str(column_name).lower():
            width = max(width, 30)
        source_ws.column_dimensions[get_column_letter(column_index)].width = width
    source_ws.row_dimensions[4].height = 34
    _apply_table_row_heights(source_ws, 5, max(5, source_last_row), 1, max(1, source_col_count))

    # Sheet 4: data quality overview plus concrete issue examples
    _title(
        quality_ws,
        "BÁO CÁO CHẤT LƯỢNG DỮ LIỆU",
        "Số liệu được tính tự động từ tệp nguồn, dựa trên các quy tắc nhận diện hiện tại.",
        5,
    )
    _section_heading(quality_ws, 4, "TỔNG HỢP LỖI", 5)
    quality_summary = [
        ["Loại vấn đề", "Số lượng", "Diễn giải"],
        ["Ô thiếu", quality.get("missing", {}).get("total_missing_cells", 0), "Ô rỗng hoặc mang ký hiệu thiếu thường gặp"],
        ["Dòng thuộc nhóm trùng", quality.get("duplicates", {}).get("duplicate_rows_count", 0), "Bao gồm cả dòng đầu tiên và các bản sao"],
        ["Bản sao dư thừa", quality.get("duplicates", {}).get("duplicate_excess_count", 0), "Số dòng có thể loại bỏ nếu giữ lần xuất hiện đầu tiên"],
        ["Ô sai định dạng", quality.get("invalid", {}).get("total_invalid_cells", 0), "Theo quy tắc suy ra từ tên cột"],
    ]
    quality_summary_last, _ = _write_table(quality_ws, 5, quality_summary[0], quality_summary[1:])
    # Use the full sheet width for the explanation column instead of leaving
    # two empty columns to the right of a cramped summary table.
    quality_ws.column_dimensions["A"].width = 28
    quality_ws.column_dimensions["B"].width = 16
    quality_ws.column_dimensions["C"].width = 22
    quality_ws.column_dimensions["D"].width = 20
    quality_ws.column_dimensions["E"].width = 24
    quality_ws.merge_cells("C5:E5")
    for row in range(6, quality_summary_last + 1):
        quality_ws.merge_cells(start_row=row, start_column=3, end_row=row, end_column=5)
        for column in range(1, 6):
            cell = quality_ws.cell(row, column)
            stripe = ROW_ALT if (row - 5) % 2 == 0 else WHITE
            cell.fill = PatternFill("solid", fgColor=stripe)
            cell.border = Border(bottom=Side(style="thin", color=BORDER))
        quality_ws.cell(row, 3).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
    # Reapply a continuous header fill across the merged explanation column.
    for column in range(1, 6):
        quality_ws.cell(5, column).fill = PatternFill("solid", fgColor=HEADER_BLUE)
        quality_ws.cell(5, column).border = Border(bottom=Side(style="medium", color=ACCENT_TEAL))
    _apply_table_row_heights(
        quality_ws, 6, max(6, quality_summary_last), 1, 5,
        merged_widths={3: sum(quality_ws.column_dimensions[get_column_letter(c)].width for c in range(3, 6))},
    )
    for row in range(6, quality_summary_last + 1):
        quality_ws.cell(row, 2).alignment = Alignment(horizontal="center", vertical="center")

    # Details: cap each class so the report remains usable for large files.
    details: list[list[Any]] = []
    missing_found = 0
    for column in dataframe.columns:
        for idx, value in enumerate(dataframe[column].tolist()):
            if is_missing_value(value):
                missing_found += 1
                if missing_found <= MAX_MISSING_DETAILS:
                    details.append(["Thiếu dữ liệu", idx + 2, str(column), value, "Ô trống hoặc ký hiệu thiếu"])

    duplicate_frame = dataframe.copy()
    for column in dataframe.columns:
        duplicate_frame[column] = duplicate_frame[column].map(
            lambda value: pd.NA if is_missing_value(value) else value
        )
    duplicate_mask = duplicate_frame.duplicated(keep=False)
    duplicate_found = 0
    for idx, is_duplicate in enumerate(duplicate_mask.tolist()):
        if is_duplicate:
            duplicate_found += 1
            if duplicate_found <= MAX_DUPLICATE_DETAILS:
                details.append(["Dòng trùng lặp", idx + 2, "Toàn bộ dòng", "", "Dòng thuộc nhóm trùng; kiểm tra trang Du_lieu_goc"])

    for item in quality.get("invalid", {}).get("samples", []):
        details.append([
            "Sai định dạng",
            item.get("row_number"),
            item.get("column"),
            item.get("value"),
            item.get("reason"),
        ])

    _section_heading(quality_ws, 12, "CHI TIẾT VẤN ĐỀ (CÓ GIỚI HẠN MẪU)", 5)
    details_last_row, _ = _write_table(
        quality_ws,
        13,
        ["Loại vấn đề", "Dòng Excel", "Tên cột", "Giá trị", "Chi tiết"],
        details,
    )
    quality_ws.freeze_panes = "A14"
    quality_ws.auto_filter.ref = f"A13:E{max(details_last_row, 13)}"
    quality_ws.column_dimensions["A"].width = 24
    quality_ws.column_dimensions["B"].width = 14
    quality_ws.column_dimensions["C"].width = 24
    quality_ws.column_dimensions["D"].width = 28
    quality_ws.column_dimensions["E"].width = 56
    _apply_table_row_heights(quality_ws, 14, max(14, details_last_row), 1, 5)

    note_row = details_last_row + 2
    if missing_found > MAX_MISSING_DETAILS:
        _set_cell(quality_ws, note_row, 1, "Lưu ý")
        _set_cell(quality_ws, note_row, 2, f"Chỉ liệt kê {MAX_MISSING_DETAILS} ô thiếu đầu tiên; tổng số ô thiếu là {missing_found}.")
        note_row += 1
    if duplicate_found > MAX_DUPLICATE_DETAILS:
        _set_cell(quality_ws, note_row, 1, "Lưu ý")
        _set_cell(quality_ws, note_row, 2, f"Chỉ liệt kê {MAX_DUPLICATE_DETAILS} dòng trùng đầu tiên; tổng số dòng thuộc nhóm trùng là {duplicate_found}.")
        note_row += 1
    invalid_total = int(quality.get("invalid", {}).get("total_invalid_cells", 0))
    invalid_samples_count = len(quality.get("invalid", {}).get("samples", []))
    if invalid_total > invalid_samples_count:
        _set_cell(quality_ws, note_row, 1, "Lưu ý")
        _set_cell(quality_ws, note_row, 2, f"Danh sách sai định dạng đang liệt kê {invalid_samples_count} mẫu; tổng số ô sai định dạng là {invalid_total}.")
    # Style note rows as part of the same blue/white report system.
    for note_index, row in enumerate(range(details_last_row + 2, note_row + 1)):
        if quality_ws.cell(row, 1).value is None and quality_ws.cell(row, 2).value is None:
            continue
        for column in range(1, 6):
            cell = quality_ws.cell(row, column)
            cell.fill = PatternFill("solid", fgColor=ROW_ALT if note_index % 2 == 0 else WHITE)
            cell.border = Border(bottom=Side(style="thin", color=BORDER))
        quality_ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=5)
        quality_ws.cell(row, 1).font = Font(name="Aptos", bold=True, color=NAVY, size=10)
        quality_ws.cell(row, 1).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1)
        quality_ws.cell(row, 2).font = Font(name="Aptos", color=DARK, size=10)
        quality_ws.cell(row, 2).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1)
        note_width = sum(quality_ws.column_dimensions[get_column_letter(c)].width for c in range(2, 6))
        note_lines = _wrapped_line_count(quality_ws.cell(row, 2).value, note_width)
        quality_ws.row_dimensions[row].height = min(100, max(28, 9 + note_lines * 16))

    # Sheet 5: suggested report narrative
    _title(
        guide_ws,
        "GỢI Ý NỘI DUNG BÁO CÁO",
        "Bản nháp được tạo tự động từ dữ liệu và cấu hình hiện tại; hãy rà soát trước khi sử dụng trong tài liệu chính thức.",
        2,
    )
    checked_columns = quality.get("invalid", {}).get("checked_columns", [])
    checked_text = ", ".join(f"{x.get('column')} ({x.get('rule')})" for x in checked_columns) or "Chưa nhận diện được cột có quy tắc định dạng tự động."
    report_rows = [
        ["1. Mục tiêu", "Xây dựng chức năng tự động tổng hợp dữ liệu Excel/CSV theo cột nhóm, hiển thị bảng kết quả và biểu đồ, đồng thời xuất báo cáo Excel nhiều trang."],
        ["2. Dữ liệu đầu vào", f"Tệp: {source_filename}; số dòng: {len(dataframe)}; số cột: {len(dataframe.columns)}."],
        ["3. Phương pháp", f"Dùng Pandas để nhóm dữ liệu theo cột '{aggregation.get('group_by', '')}' và thực hiện phép tính '{aggregation_name.lower()}'. Bảng tổng hợp trong báo cáo chứa {len(aggregation.get('data', []))} nhóm thuộc danh sách Top N được chọn."],
        ["4. Kiểm tra chất lượng", f"Phát hiện {quality.get('missing', {}).get('total_missing_cells', 0)} ô thiếu; {quality.get('duplicates', {}).get('duplicate_excess_count', 0)} bản sao dư thừa; {quality.get('invalid', {}).get('total_invalid_cells', 0)} ô sai định dạng. Cột đã được kiểm tra theo quy tắc suy ra: {checked_text}"],
        ["5. Kết quả tổng hợp", top_text],
        ["6. Tệp đầu ra", "Workbook gồm các trang Tong_quan, Bang_tong_hop, Du_lieu_goc, Chat_luong_du_lieu và Goi_y_bao_cao. Trang Bang_tong_hop có biểu đồ cột Excel khi có giá trị số phù hợp."],
        ["7. Giới hạn", "Quy tắc sai định dạng được suy ra từ tên cột, không thay thế việc xác nhận nghiệp vụ. Bảng tổng hợp tuân theo lựa chọn Top N; dữ liệu nguồn đầy đủ nằm riêng trong trang Du_lieu_goc. Các ô thiếu/sai được thống kê nhưng không tự sửa trong báo cáo này."],
        ["8. Gợi ý khi viết báo cáo", "Nêu cách chọn tệp, chọn cột nhóm và phép tính; chụp ảnh giao diện thống kê; đối chiếu một vài nhóm với dữ liệu nguồn; giải thích các chỉ số chất lượng và trình bày giới hạn của quy tắc tự động."],
    ]
    guide_last, _ = _write_table(guide_ws, 4, ["Mục", "Nội dung gợi ý"], report_rows)

    # Match the guide table header to the four medium-blue section bands
    # on the Tong_quan sheet: same DataFlow blue, white text and heading weight.
    for column in (1, 2):
        header_cell = guide_ws.cell(4, column)
        header_cell.fill = PatternFill("solid", fgColor=HEADER_BLUE)
        header_cell.font = Font(name="Aptos", bold=True, color=WHITE, size=11)
        header_cell.alignment = Alignment(
            horizontal="left",
            vertical="center",
            wrap_text=True,
        )
        header_cell.border = Border(
            bottom=Side(style="medium", color=ACCENT_TEAL)
        )
    guide_ws.row_dimensions[4].height = 27

    guide_ws.column_dimensions["A"].width = 30
    guide_ws.column_dimensions["B"].width = 82

    # Keep label and content on the same top baseline. Use a narrower content
    # column with real wrapping so the sheet remains readable on screen and
    # prints without extremely wide pages.
    for row in range(5, guide_last + 1):
        label_cell = guide_ws.cell(row, 1)
        content_cell = guide_ws.cell(row, 2)
        label_cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1)
        content_cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1)
        stripe = ROW_ALT if (row - 4) % 2 == 0 else WHITE
        for column in (1, 2):
            cell = guide_ws.cell(row, column)
            cell.fill = PatternFill("solid", fgColor=stripe)
            cell.border = Border(bottom=Side(style="thin", color=BORDER))
    _apply_table_row_heights(guide_ws, 5, max(5, guide_last), 1, 2, min_height=32, max_height=120)
    for row in range(5, guide_last + 1):
        for column in (1, 2):
            guide_ws.cell(row, column).alignment = Alignment(
                horizontal="left", vertical="top", wrap_text=True, indent=1
            )
    guide_ws.freeze_panes = "A5"

    # Common workbook properties and final output
    wb.properties.title = "DataFlow - Báo cáo thống kê dữ liệu"
    wb.properties.subject = "Tổng hợp và kiểm tra chất lượng dữ liệu Excel/CSV"
    wb.properties.creator = "DataFlow"
    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False
        ws.sheet_view.zoomScale = 90
        ws.sheet_properties.tabColor = HEADER_BLUE
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.page_setup.orientation = "landscape" if ws.title in {"Bang_tong_hop", "Du_lieu_goc", "Chat_luong_du_lieu"} else "portrait"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.sheet_properties.pageSetUpPr.autoPageBreaks = False
        ws.page_margins.left = 0.25
        ws.page_margins.right = 0.25
        ws.page_margins.top = 0.5
        ws.page_margins.bottom = 0.5
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
