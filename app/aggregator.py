"""Tong hop du lieu cho Do an 2.

Module nay cung cap danh sach cot co the dung de tinh toan va tong hop theo nhom.
Khong thay doi tep du lieu goc.
"""
from __future__ import annotations

from typing import Any, Literal

import pandas as pd

from app.analyzer import (
    infer_column_type,
    is_missing_value,
    normalize_column_name,
    parse_numeric,
)

AggregationType = Literal["count", "sum", "mean"]

# Cac cot nay thuong la ma dinh danh; khong nen dua vao phan tinh so hoc tu dong.
IDENTIFIER_HINTS = (
    "maso", "masp", "ma", "id", "code", "sku", "barcode",
    "email", "phone", "mobile", "sdt", "dienthoai", "ngay", "date",
    "zip", "postal", "cccd", "cmnd",
)


def get_numeric_columns(dataframe: pd.DataFrame) -> list[str]:
    """Tra ve cot du lieu co the tinh tong/trung binh.

    Uu tien cot co ten the hien ro la so (SoLuong, DonGia, DoanhThu...).
    Cac cot khac duoc xem la cot so neu phan lon gia tri co the chuyen thanh so,
    tru cac cot co ten giong ma dinh danh.
    """
    numeric_columns: list[str] = []

    for column in dataframe.columns:
        name = str(column)
        rule = infer_column_type(name)
        non_missing_values = [
            value for value in dataframe[column].tolist()
            if not is_missing_value(value)
        ]
        parsed = [parse_numeric(value) for value in non_missing_values]
        valid_count = sum(value is not None for value in parsed)

        if valid_count == 0:
            continue

        if rule in {"number", "integer"}:
            numeric_columns.append(name)
            continue

        normalized = normalize_column_name(name)
        if any(normalized.startswith(hint) for hint in IDENTIFIER_HINTS):
            continue

        if non_missing_values and (valid_count / len(non_missing_values)) >= 0.8:
            numeric_columns.append(name)

    return numeric_columns


def _group_label(value: Any) -> str:
    """Chuyen gia tri nhom thanh nhan hien thi an toan."""
    if is_missing_value(value):
        return "Chưa phân loại"
    text = str(value).strip()
    return text if text else "Chưa phân loại"


def _clean_number(value: float | None) -> int | float | None:
    if value is None:
        return None
    number = float(value)
    if not pd.notna(number):
        return None
    if number.is_integer():
        return int(number)
    return round(number, 4)


def aggregate_dataframe(
    dataframe: pd.DataFrame,
    *,
    group_by: str,
    aggregation: AggregationType = "count",
    value_column: str | None = None,
    top_n: int = 10,
) -> dict[str, Any]:
    """Tong hop du lieu theo mot cot nhom.

    count: dem so dong trong moi nhom.
    sum: tinh tong cot so hop le theo moi nhom.
    mean: tinh trung binh cot so hop le theo moi nhom.
    """
    if group_by not in [str(column) for column in dataframe.columns]:
        raise ValueError("Cột nhóm không tồn tại trong tệp dữ liệu.")
    if aggregation not in {"count", "sum", "mean"}:
        raise ValueError("Phép tổng hợp không hợp lệ.")
    if not isinstance(top_n, int) or not 1 <= top_n <= 50:
        raise ValueError("Số nhóm hiển thị phải nằm trong khoảng từ 1 đến 50.")

    # Tim dung cot theo ten hien thi. Ten cot duoc chuyen thanh chuoi tu khi doc API.
    column_lookup = {str(column): column for column in dataframe.columns}
    actual_group_column = column_lookup[group_by]
    group_labels = dataframe[actual_group_column].map(_group_label)

    if aggregation in {"sum", "mean"}:
        if not value_column:
            raise ValueError("Hãy chọn cột số cần tính tổng hoặc trung bình.")
        if value_column not in column_lookup:
            raise ValueError("Cột số cần tính không tồn tại trong tệp dữ liệu.")
        available_numeric_columns = get_numeric_columns(dataframe)
        if value_column not in available_numeric_columns:
            raise ValueError(
                "Cột được chọn chưa được nhận diện là cột số. "
                "Hãy chọn một cột số hợp lệ trong danh sách."
            )
        actual_value_column = column_lookup[value_column]
        numeric_values = dataframe[actual_value_column].map(parse_numeric)
        excluded_values = int(numeric_values.isna().sum())
    else:
        numeric_values = None
        excluded_values = 0

    # Gom nhom theo nhan hien thi, cac gia tri thieu duoc gom vao "Chưa phân loại".
    work = pd.DataFrame({"__group_label": group_labels})
    if numeric_values is not None:
        work["__numeric_value"] = numeric_values.to_numpy()

    results: list[dict[str, Any]] = []
    grouped = work.groupby("__group_label", sort=False, dropna=False)

    for label, group in grouped:
        row_count = int(len(group))
        valid_count = 0

        if aggregation == "count":
            value: int | float | None = row_count
            metric_label = "Số dòng"
        else:
            valid_values = group["__numeric_value"].dropna()
            valid_count = int(valid_values.count())
            if valid_count == 0:
                value = None
            elif aggregation == "sum":
                value = _clean_number(float(valid_values.sum()))
            else:
                value = _clean_number(float(valid_values.mean()))
            metric_label = "Tổng" if aggregation == "sum" else "Trung bình"

        results.append({
            "group": str(label),
            "value": value,
            "row_count": row_count,
            "valid_value_count": valid_count if aggregation != "count" else row_count,
        })

    # Xep nhom co gia tri lon o tren. Nhom khong co gia tri so dat cuoi danh sach.
    results.sort(
        key=lambda item: (
            item["value"] is not None,
            float(item["value"]) if item["value"] is not None else float("-inf"),
        ),
        reverse=True,
    )

    total_groups = len(results)
    shown_results = results[:top_n]

    return {
        "group_by": group_by,
        "aggregation": aggregation,
        "value_column": value_column if aggregation != "count" else None,
        "metric_label": metric_label if results else ("Số dòng" if aggregation == "count" else ("Tổng" if aggregation == "sum" else "Trung bình")),
        "total_rows": int(len(dataframe)),
        "total_groups": total_groups,
        "groups_returned": len(shown_results),
        "top_n": top_n,
        "excluded_values": excluded_values,
        "data": shown_results,
        "notes": [
            "Tổng hợp được tính trên toàn bộ dữ liệu của tệp, không chỉ các dòng đang xem trước.",
            "Giá trị thiếu ở cột nhóm được gom vào nhóm 'Chưa phân loại'.",
            "Với phép tổng/trung bình, ô không thể chuyển thành số được bỏ qua; số ô bị bỏ qua được báo riêng.",
            "Biểu đồ chỉ hiển thị tối đa số nhóm đã chọn; thứ tự được sắp theo giá trị tổng hợp giảm dần.",
        ],
    }
