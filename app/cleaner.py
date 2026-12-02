"""Chuc nang lam sach dataframe cho Do an 2.

Luu y: khong ghi de du lieu goc. Ham tra ve dataframe moi va bao cao thao tac.
"""

from __future__ import annotations

from typing import Any, Literal

import pandas as pd

from app.analyzer import (
    infer_column_type,
    is_missing_value,
    normalize_column_name,
    parse_numeric,
    validate_value,
)

MissingStrategy = Literal["keep", "fill_numeric_median", "drop_rows"]
InvalidStrategy = Literal["keep", "blank", "drop_rows"]


def _normalize_missing_values(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Chuyen chuoi rong/NA/NULL thanh missing value de xu ly thong nhat."""
    result = dataframe.copy()
    for column in result.columns:
        result[column] = result[column].map(
            lambda value: pd.NA if is_missing_value(value) else value
        )
    return result


def _fill_numeric_missing_with_median(
    dataframe: pd.DataFrame,
) -> tuple[pd.DataFrame, int, list[str]]:
    """Dien o thieu trong cot so bang trung vi; khong tu dien email/ngay/dien thoai."""
    result = dataframe.copy()
    filled_count = 0
    skipped_columns: list[str] = []

    for column in result.columns:
        rule = infer_column_type(column)
        if rule not in {"number", "integer"}:
            continue

        missing_mask = result[column].map(is_missing_value)
        missing_count = int(missing_mask.sum())
        if missing_count == 0:
            continue

        numeric_values: list[float] = []
        normalized_name = normalize_column_name(column)
        for value in result.loc[~missing_mask, column].tolist():
            # Khong dua gia tri sai dinh dang vao tinh trung vi.
            if validate_value(value, rule, normalized_name) is not None:
                continue
            number = parse_numeric(value)
            if number is not None:
                numeric_values.append(number)

        if not numeric_values:
            skipped_columns.append(str(column))
            continue

        median = float(pd.Series(numeric_values, dtype="float64").median())
        if rule == "integer":
            fill_value: int | float = int(round(median))
        else:
            fill_value = int(median) if median.is_integer() else median

        result.loc[missing_mask, column] = fill_value
        filled_count += missing_count

    return result, filled_count, skipped_columns


def _normalize_known_types(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Chuyen cac gia tri so hop le ve kieu so de Excel co the tinh toan."""
    result = dataframe.copy()

    for column in result.columns:
        rule = infer_column_type(column)
        if rule not in {"number", "integer"}:
            continue

        normalized_name = normalize_column_name(column)
        normalized_values: list[Any] = []
        for value in result[column].tolist():
            if is_missing_value(value):
                normalized_values.append(pd.NA)
                continue

            if validate_value(value, rule, normalized_name) is not None:
                # Neu nguoi dung chon giu loi, giu nguyen gia tri de khong lam mat du lieu.
                normalized_values.append(value)
                continue

            number = parse_numeric(value)
            if number is None:
                normalized_values.append(value)
            elif rule == "integer":
                normalized_values.append(int(number))
            elif number.is_integer():
                normalized_values.append(int(number))
            else:
                normalized_values.append(number)

        result[column] = pd.Series(normalized_values, index=result.index, dtype="object")

    return result


def clean_dataframe(
    dataframe: pd.DataFrame,
    *,
    missing_strategy: MissingStrategy = "keep",
    remove_duplicates: bool = True,
    invalid_strategy: InvalidStrategy = "blank",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Lam sach du lieu theo cac lua chon cua nguoi dung.

    Thu tu xu ly:
    1. Chuan hoa cac dau hieu thieu du lieu.
    2. Xu ly gia tri sai dinh dang.
    3. Xu ly cac dong co o thieu.
    4. Loai bo dong trung lap neu duoc chon.
    5. Chuan hoa cac gia tri so hop le thanh kieu so.
    """
    allowed_missing = {"keep", "fill_numeric_median", "drop_rows"}
    allowed_invalid = {"keep", "blank", "drop_rows"}
    if missing_strategy not in allowed_missing:
        raise ValueError("Cach xu ly du lieu thieu khong hop le.")
    if invalid_strategy not in allowed_invalid:
        raise ValueError("Cach xu ly du lieu sai dinh dang khong hop le.")

    original_rows = int(len(dataframe))
    result = _normalize_missing_values(dataframe)

    invalid_cells_blank = 0
    invalid_rows_to_drop: set[Any] = set()
    invalid_rows_flagged: set[Any] = set()

    for column in result.columns:
        rule = infer_column_type(column)
        if rule is None:
            continue

        normalized_name = normalize_column_name(column)
        for index, value in result[column].items():
            if is_missing_value(value):
                continue
            reason = validate_value(value, rule, normalized_name)
            if reason is None:
                continue

            invalid_rows_flagged.add(index)
            if invalid_strategy == "blank":
                result.at[index, column] = pd.NA
                invalid_cells_blank += 1
            elif invalid_strategy == "drop_rows":
                invalid_rows_to_drop.add(index)

    removed_invalid_rows = 0
    if invalid_strategy == "drop_rows" and invalid_rows_to_drop:
        before = len(result)
        result = result.drop(index=list(invalid_rows_to_drop))
        removed_invalid_rows = int(before - len(result))

    removed_missing_rows = 0
    if missing_strategy == "drop_rows" and not result.empty:
        missing_mask = pd.Series(False, index=result.index)
        for column in result.columns:
            missing_mask = missing_mask | result[column].map(is_missing_value)
        before = len(result)
        result = result.loc[~missing_mask].copy()
        removed_missing_rows = int(before - len(result))

    filled_numeric_missing_cells = 0
    columns_missing_numeric_median: list[str] = []
    if missing_strategy == "fill_numeric_median":
        result, filled_numeric_missing_cells, columns_missing_numeric_median = (
            _fill_numeric_missing_with_median(result)
        )

    removed_duplicate_rows = 0
    if remove_duplicates and not result.empty:
        before = len(result)
        result = result.drop_duplicates(keep="first").copy()
        removed_duplicate_rows = int(before - len(result))

    result = _normalize_known_types(result)
    result = result.reset_index(drop=True)

    summary: dict[str, Any] = {
        "original_rows": original_rows,
        "final_rows": int(len(result)),
        "removed_invalid_rows": removed_invalid_rows,
        "removed_missing_rows": removed_missing_rows,
        "removed_duplicate_rows": removed_duplicate_rows,
        "invalid_cells_blank": invalid_cells_blank,
        "invalid_rows_detected": len(invalid_rows_flagged),
        "filled_numeric_missing_cells": filled_numeric_missing_cells,
        "columns_without_numeric_median": columns_missing_numeric_median,
        "missing_strategy": missing_strategy,
        "invalid_strategy": invalid_strategy,
        "remove_duplicates": remove_duplicates,
        "notes": [
            "Tep goc duoc giu nguyen; ket qua duoc xuat thanh mot tep Excel moi.",
            "Neu chon dien trung vi, chi cac cot duoc nhan dien la so/so nguyen duoc dien; cot van ban, email, ngay va dien thoai van giu o thieu.",
            "Neu chon thay gia tri sai dinh dang bang o trong, gia tri loi se bi xoa khoi o tuong ung; khong tu doan gia tri dung.",
        ],
    }
    return result, summary
