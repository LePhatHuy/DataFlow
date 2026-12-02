"""Phân tích chất lượng dữ liệu cho tệp Excel/CSV."""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any

import pandas as pd

MISSING_TEXT_VALUES = {"", "na", "n/a", "null", "none", "nan"}
MAX_INVALID_SAMPLES = 50
MAX_DUPLICATE_ROW_SAMPLES = 50

EMAIL_RE = re.compile(r"^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+$", re.IGNORECASE)

PHONE_HINTS = ("sdt", "dienthoai", "phone", "mobile", "telephone", "tel")
EMAIL_HINTS = ("email", "e-mail", "mail")
DATE_HINTS = ("ngay", "date", "dob", "birth", "thoigian", "timestamp")
NUMERIC_HINTS = (
    "soluong", "quantity", "qty", "count", "gia", "price", "cost",
    "amount", "thanhtien", "tien", "doanhthu", "revenue", "salary",
    "luong", "diem", "score", "percent", "tyle", "rate", "tuoi",
    "age", "tong", "total", "weight", "height", "khoiluong", "chieucao",
)
INTEGER_HINTS = ("soluong", "quantity", "qty", "count", "tuoi", "age")
NONNEGATIVE_HINTS = (
    "soluong", "quantity", "qty", "count", "gia", "price", "cost",
    "amount", "thanhtien", "tien", "tuoi", "age", "weight", "height",
    "khoiluong", "chieucao",
)


def normalize_column_name(value: Any) -> str:
    """Chuẩn hóa tên cột để nhận biết tên tiếng Việt có dấu."""
    text = str(value).replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^a-zA-Z0-9]", "", text).lower()


def is_missing_value(value: Any) -> bool:
    """Nhận diện ô thiếu: null/NaN và chuỗi rỗng hoặc ký hiệu thiếu phổ biến."""
    if value is None:
        return True
    try:
        missing = pd.isna(value)
        if isinstance(missing, bool) and missing:
            return True
    except (TypeError, ValueError):
        pass
    if isinstance(value, str) and value.strip().lower() in MISSING_TEXT_VALUES:
        return True
    return False


def infer_column_type(column_name: Any) -> str | None:
    """Suy ra quy tắc kiểm tra từ tên cột; không cố đoán mọi cột tự do."""
    name = normalize_column_name(column_name)
    if any(hint.replace("-", "") in name for hint in EMAIL_HINTS):
        return "email"
    if any(hint in name for hint in PHONE_HINTS):
        return "phone"
    if any(hint in name for hint in DATE_HINTS):
        return "date"
    if any(hint in name for hint in NUMERIC_HINTS):
        return "integer" if any(hint in name for hint in INTEGER_HINTS) else "number"
    return None


def parse_numeric(value: Any) -> float | None:
    """Đổi một giá trị thường gặp thành số, hỗ trợ dấu phân cách Việt/Anh."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None

    text = str(value).strip()
    if not text:
        return None

    negative_parentheses = text.startswith("(") and text.endswith(")")
    if negative_parentheses:
        text = text[1:-1].strip()

    # Bỏ ký hiệu tiền tệ và khoảng trắng thường gặp.
    text = re.sub(r"(?i)(vnd|vnđ|đ|₫|usd|\$|€|£|%)", "", text)
    text = re.sub(r"\s+", "", text)
    if not text:
        return None

    if "," in text and "." in text:
        # Dấu phân cách xuất hiện sau cùng thường là dấu thập phân.
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        pieces = text.split(",")
        if len(pieces) > 2 and all(len(piece) == 3 for piece in pieces[1:]):
            text = "".join(pieces)
        elif len(pieces) == 2 and len(pieces[1]) == 3 and pieces[0].lstrip("+-").isdigit():
            text = "".join(pieces)  # Ví dụ 1,234
        else:
            text = text.replace(",", ".")
    elif text.count(".") > 1:
        pieces = text.split(".")
        if all(len(piece) == 3 for piece in pieces[1:]):
            text = "".join(pieces)
        else:
            return None

    try:
        number = float(text)
    except ValueError:
        return None

    if not math.isfinite(number):
        return None
    if negative_parentheses:
        number = -abs(number)
    return number


def validate_value(value: Any, rule: str, normalized_name: str) -> str | None:
    """Trả về lý do sai định dạng nếu giá trị vi phạm quy tắc nhận diện."""
    if rule == "email":
        if not EMAIL_RE.fullmatch(str(value).strip()):
            return "Địa chỉ email không đúng định dạng."
        return None

    if rule == "phone":
        text = str(value).strip()
        cleaned = re.sub(r"[\s().-]", "", text)
        if cleaned.startswith("00"):
            cleaned = "+" + cleaned[2:]
        digits = cleaned[1:] if cleaned.startswith("+") else cleaned
        if not digits.isdigit() or not (8 <= len(digits) <= 15):
            return "Số điện thoại cần có từ 8 đến 15 chữ số (có thể có mã quốc gia)."
        return None

    if rule == "date":
        try:
            parsed = pd.to_datetime(value, errors="coerce", dayfirst=True)
            if pd.isna(parsed):
                return "Giá trị không nhận diện được là ngày/giờ."
        except (TypeError, ValueError, OverflowError):
            return "Giá trị không nhận diện được là ngày/giờ."
        return None

    if rule in {"number", "integer"}:
        number = parse_numeric(value)
        if number is None:
            return "Giá trị cần là số nhưng không chuyển đổi được."
        if rule == "integer" and not number.is_integer():
            return "Giá trị cần là số nguyên."
        if any(hint in normalized_name for hint in NONNEGATIVE_HINTS) and number < 0:
            return "Giá trị không được âm theo quy tắc của cột."
        return None

    return None


def analyze_dataframe(dataframe: pd.DataFrame) -> dict[str, Any]:
    """Tạo báo cáo ô thiếu, dòng trùng và ô sai định dạng."""
    total_rows, total_columns = dataframe.shape

    missing_columns: list[dict[str, Any]] = []
    total_missing_cells = 0
    missing_masks: dict[Any, pd.Series] = {}

    for column in dataframe.columns:
        mask = dataframe[column].map(is_missing_value)
        missing_masks[column] = mask
        count = int(mask.sum())
        total_missing_cells += count
        if count:
            missing_columns.append({
                "column": str(column),
                "count": count,
                "percentage": round((count / total_rows) * 100, 2) if total_rows else 0,
            })

    # Chuẩn hóa ô thiếu về pd.NA để các ô rỗng tương đương khi tìm dòng trùng.
    duplicate_frame = dataframe.copy()
    for column in dataframe.columns:
        duplicate_frame[column] = dataframe[column].mask(missing_masks[column], pd.NA)

    duplicate_mask = duplicate_frame.duplicated(keep=False)
    duplicate_rows_count = int(duplicate_mask.sum())
    duplicate_excess_count = int(duplicate_frame.duplicated(keep="first").sum())
    duplicate_row_numbers = [int(index) + 2 for index in dataframe.index[duplicate_mask][:MAX_DUPLICATE_ROW_SAMPLES]]

    invalid_counts: dict[str, int] = {}
    invalid_samples: list[dict[str, Any]] = []
    checked_columns: list[dict[str, str]] = []
    total_invalid_cells = 0

    for column in dataframe.columns:
        rule = infer_column_type(column)
        if rule is None:
            continue
        checked_columns.append({"column": str(column), "rule": rule})
        normalized_name = normalize_column_name(column)
        count_for_column = 0

        for row_position, value in enumerate(dataframe[column].tolist()):
            if is_missing_value(value):
                continue
            reason = validate_value(value, rule, normalized_name)
            if reason:
                count_for_column += 1
                total_invalid_cells += 1
                if len(invalid_samples) < MAX_INVALID_SAMPLES:
                    invalid_samples.append({
                        "row_number": row_position + 2,
                        "column": str(column),
                        "value": str(value),
                        "reason": reason,
                    })

        if count_for_column:
            invalid_counts[str(column)] = count_for_column

    invalid_by_column = [
        {"column": column, "count": count}
        for column, count in invalid_counts.items()
    ]

    return {
        "total_rows": int(total_rows),
        "total_columns": int(total_columns),
        "missing": {
            "total_missing_cells": total_missing_cells,
            "columns": missing_columns,
        },
        "duplicates": {
            "duplicate_rows_count": duplicate_rows_count,
            "duplicate_excess_count": duplicate_excess_count,
            "sample_row_numbers": duplicate_row_numbers,
            "sample_limit": MAX_DUPLICATE_ROW_SAMPLES,
        },
        "invalid": {
            "total_invalid_cells": total_invalid_cells,
            "by_column": invalid_by_column,
            "samples": invalid_samples,
            "sample_limit": MAX_INVALID_SAMPLES,
            "checked_columns": checked_columns,
        },
        "notes": [
            "Số dòng trong mẫu được tính theo tệp gốc có một dòng tiêu đề; dòng dữ liệu đầu tiên là dòng 2.",
            "Định dạng sai được kiểm tra theo quy tắc suy ra từ tên cột như số lượng, giá, ngày, email và điện thoại.",
            "Các cột tự do không nhận diện được loại dữ liệu sẽ chưa được kết luận là sai định dạng.",
        ],
    }
