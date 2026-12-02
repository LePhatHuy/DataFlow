"""Security checks for user-provided CSV and Excel files.

The application does not extract uploaded archives. XLSX ZIP metadata and
worksheet XML are inspected under strict resource limits before Pandas opens
an uploaded workbook.
"""
from __future__ import annotations

import csv
import re
import zipfile
from pathlib import Path

from defusedxml import ElementTree as SafeET
from openpyxl.utils.cell import coordinate_to_tuple

from app.config import MAX_UPLOAD_BYTES

# Conservative limits for a single-process application. They can be tuned
# after load testing on the actual production host.
MAX_DATA_ROWS = 50_000
MAX_DATA_COLUMNS = 100
MAX_DATA_CELLS = 500_000
MAX_CELL_CHARS = 32_767
MAX_XLSX_ENTRIES = 300
MAX_XLSX_SHEETS = 20
MAX_XLSX_UNCOMPRESSED_BYTES = 80 * 1024 * 1024
MAX_XLSX_MEMBER_BYTES = 48 * 1024 * 1024
MAX_XLSX_COMPRESSION_RATIO = 200

_UPLOAD_NAME_RE = re.compile(r"^[0-9a-f]{32}\.(?:csv|xlsx|xls)$")
_EXPORT_NAME_RE = re.compile(r"^(?:report_)?[0-9a-f]{32}\.xlsx$")
_XLS_OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")


class UnsafeFileError(ValueError):
    """Raised when an uploaded/stored file violates a safety limit."""


def resolve_managed_path(root: Path, name: str, *, kind: str) -> Path:
    """Resolve a generated storage name without allowing path traversal."""
    if not isinstance(name, str) or not name:
        raise UnsafeFileError("Tên tệp lưu trữ không hợp lệ.")

    pattern = _UPLOAD_NAME_RE if kind == "upload" else _EXPORT_NAME_RE
    if not pattern.fullmatch(name):
        raise UnsafeFileError("Tên tệp lưu trữ không hợp lệ.")

    resolved_root = root.resolve()
    candidate = resolved_root / name
    # Do not follow symlinks placed in a managed storage directory.
    if candidate.is_symlink():
        raise UnsafeFileError("Đường dẫn tệp lưu trữ không hợp lệ.")
    resolved_candidate = candidate.resolve(strict=False)
    try:
        resolved_candidate.relative_to(resolved_root)
    except ValueError as exc:
        raise UnsafeFileError("Đường dẫn tệp nằm ngoài vùng lưu trữ cho phép.") from exc
    if resolved_candidate.parent != resolved_root:
        raise UnsafeFileError("Đường dẫn tệp lưu trữ không hợp lệ.")
    return resolved_candidate


def resolve_upload_path(root: Path, stored_name: str) -> Path:
    return resolve_managed_path(root, stored_name, kind="upload")


def resolve_export_path(root: Path, stored_name: str) -> Path:
    return resolve_managed_path(root, stored_name, kind="export")


def _check_common_file(path: Path) -> str:
    if not path.is_file() or path.is_symlink():
        raise UnsafeFileError("Tệp không tồn tại hoặc không hợp lệ.")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise UnsafeFileError("Không thể đọc thông tin tệp.") from exc
    if size <= 0:
        raise UnsafeFileError("Tệp đang trống.")
    if size > MAX_UPLOAD_BYTES:
        raise UnsafeFileError("Dung lượng tệp vượt quá giới hạn cho phép.")
    return path.suffix.lower()


def _check_csv(path: Path) -> None:
    # Reject binary content before invoking a CSV parser.
    with path.open("rb") as raw:
        while True:
            block = raw.read(1024 * 1024)
            if not block:
                break
            if b"\x00" in block:
                raise UnsafeFileError("Tệp CSV chứa dữ liệu nhị phân không hợp lệ.")

    csv.field_size_limit(MAX_CELL_CHARS)
    last_decode_error: Exception | None = None
    for encoding in ("utf-8-sig", "cp1258"):
        try:
            with path.open("r", encoding=encoding, newline="") as stream:
                reader = csv.reader(stream, strict=True)
                header = next(reader, None)
                if header is None or not header:
                    raise UnsafeFileError("Tệp CSV không có hàng tiêu đề.")
                if len(header) > MAX_DATA_COLUMNS:
                    raise UnsafeFileError(
                        f"Tệp có quá nhiều cột. Giới hạn hiện tại là {MAX_DATA_COLUMNS} cột."
                    )
                if any(len(value) > MAX_CELL_CHARS for value in header):
                    raise UnsafeFileError(
                        f"Một ô dữ liệu vượt quá {MAX_CELL_CHARS:,} ký tự."
                    )

                row_count = 0
                cell_count = len(header)
                for row in reader:
                    row_count += 1
                    if row_count > MAX_DATA_ROWS:
                        raise UnsafeFileError(
                            f"Tệp có quá nhiều dòng. Giới hạn hiện tại là {MAX_DATA_ROWS:,} dòng dữ liệu."
                        )
                    if len(row) > MAX_DATA_COLUMNS:
                        raise UnsafeFileError(
                            f"Tệp có quá nhiều cột. Giới hạn hiện tại là {MAX_DATA_COLUMNS} cột."
                        )
                    for value in row:
                        if len(value) > MAX_CELL_CHARS:
                            raise UnsafeFileError(
                                f"Một ô dữ liệu vượt quá {MAX_CELL_CHARS:,} ký tự."
                            )
                    cell_count += len(row)
                    if cell_count > MAX_DATA_CELLS:
                        raise UnsafeFileError(
                            f"Tệp vượt quá giới hạn {MAX_DATA_CELLS:,} ô dữ liệu."
                        )
            return
        except UnicodeDecodeError as exc:
            last_decode_error = exc
            continue
        except csv.Error as exc:
            raise UnsafeFileError("Cấu trúc CSV không hợp lệ hoặc có ô quá lớn.") from exc
    raise UnsafeFileError("Không thể giải mã tệp CSV. Hãy dùng UTF-8 hoặc Windows-1258.") from last_decode_error


def _safe_zip_member_name(name: str) -> bool:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or "\x00" in normalized:
        return False
    parts = normalized.rstrip("/").split("/")
    return bool(parts) and all(part not in {"", ".", ".."} for part in parts)


def _check_sheet_xml(archive: zipfile.ZipFile, member: zipfile.ZipInfo, counts: dict[str, int]) -> None:
    try:
        with archive.open(member, "r") as xml_stream:
            for event, element in SafeET.iterparse(xml_stream, events=("start", "end")):
                tag = element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""
                if event == "start" and tag == "dimension":
                    reference = element.attrib.get("ref", "")
                    if reference:
                        end_reference = reference.split(":")[-1]
                        try:
                            row_number, column_number = coordinate_to_tuple(end_reference)
                        except (ValueError, TypeError):
                            raise UnsafeFileError("Kích thước trang tính Excel không hợp lệ.")
                        if row_number > MAX_DATA_ROWS + 1 or column_number > MAX_DATA_COLUMNS:
                            raise UnsafeFileError("Trang tính Excel vượt quá giới hạn dòng hoặc cột.")
                elif event == "start" and tag == "row":
                    raw_row = element.attrib.get("r")
                    if raw_row and raw_row.isdigit() and int(raw_row) > MAX_DATA_ROWS + 1:
                        raise UnsafeFileError("Trang tính Excel vượt quá giới hạn số dòng.")
                elif event == "start" and tag == "c":
                    reference = element.attrib.get("r", "")
                    try:
                        row_number, column_number = coordinate_to_tuple(reference)
                    except (ValueError, TypeError):
                        raise UnsafeFileError("Tệp Excel chứa địa chỉ ô không hợp lệ.")
                    if row_number > MAX_DATA_ROWS + 1 or column_number > MAX_DATA_COLUMNS:
                        raise UnsafeFileError("Trang tính Excel vượt quá giới hạn dòng hoặc cột.")
                    counts["cells"] += 1
                    if counts["cells"] > MAX_DATA_CELLS:
                        raise UnsafeFileError(
                            f"Tệp Excel vượt quá giới hạn {MAX_DATA_CELLS:,} ô dữ liệu."
                        )
                elif event == "end":
                    element.clear()
    except UnsafeFileError:
        raise
    except Exception as exc:
        raise UnsafeFileError("Cấu trúc XML trong tệp Excel không hợp lệ hoặc không an toàn.") from exc


def _check_xlsx(path: Path) -> None:
    if not zipfile.is_zipfile(path):
        raise UnsafeFileError("Tệp .xlsx không có cấu trúc ZIP/Excel hợp lệ.")

    try:
        with zipfile.ZipFile(path, "r") as archive:
            infos = archive.infolist()
            if not infos or len(infos) > MAX_XLSX_ENTRIES:
                raise UnsafeFileError("Tệp Excel chứa quá nhiều thành phần bên trong.")

            names: set[str] = set()
            total_uncompressed = 0
            sheet_members: list[zipfile.ZipInfo] = []
            shared_strings_member: zipfile.ZipInfo | None = None

            for info in infos:
                if not _safe_zip_member_name(info.filename):
                    raise UnsafeFileError("Tệp Excel chứa đường dẫn thành phần không hợp lệ.")
                if info.filename in names:
                    raise UnsafeFileError("Tệp Excel chứa thành phần ZIP trùng tên.")
                names.add(info.filename)
                if info.flag_bits & 0x1:
                    raise UnsafeFileError("Không hỗ trợ tệp Excel được mã hóa bằng mật khẩu.")
                if info.file_size > MAX_XLSX_MEMBER_BYTES:
                    raise UnsafeFileError("Một thành phần Excel đã giải nén vượt quá giới hạn cho phép.")

                total_uncompressed += info.file_size
                if total_uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES:
                    raise UnsafeFileError("Tệp Excel có kích thước sau giải nén quá lớn.")

                if info.file_size > 1024 * 1024:
                    ratio = info.file_size / max(info.compress_size, 1)
                    if ratio > MAX_XLSX_COMPRESSION_RATIO:
                        raise UnsafeFileError("Tệp Excel có tỷ lệ nén bất thường và bị từ chối.")

                if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", info.filename):
                    sheet_members.append(info)
                if info.filename == "xl/sharedStrings.xml":
                    shared_strings_member = info
                if info.filename.lower().endswith("vbaproject.bin"):
                    raise UnsafeFileError("Không hỗ trợ tệp Excel có chứa macro.")
                if info.filename.startswith("xl/externalLinks/"):
                    raise UnsafeFileError("Không hỗ trợ workbook chứa liên kết ngoài.")

            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names or not sheet_members:
                raise UnsafeFileError("Tệp không có cấu trúc workbook Excel hợp lệ.")
            if len(sheet_members) > MAX_XLSX_SHEETS:
                raise UnsafeFileError(f"Workbook vượt quá giới hạn {MAX_XLSX_SHEETS} trang tính.")

            cell_counts = {"cells": 0}
            for member in sheet_members:
                _check_sheet_xml(archive, member, cell_counts)

            if shared_strings_member is not None:
                # Shared strings can be expanded in memory by spreadsheet readers.
                if shared_strings_member.file_size > 24 * 1024 * 1024:
                    raise UnsafeFileError("Danh sách chuỗi dùng chung trong Excel quá lớn.")
                string_count = 0
                try:
                    with archive.open(shared_strings_member, "r") as stream:
                        for event, element in SafeET.iterparse(stream, events=("start", "end")):
                            tag = element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""
                            if event == "start" and tag == "si":
                                string_count += 1
                                if string_count > MAX_DATA_CELLS:
                                    raise UnsafeFileError("Excel chứa quá nhiều chuỗi dùng chung.")
                            if event == "end" and tag == "t":
                                if len(element.text or "") > MAX_CELL_CHARS:
                                    raise UnsafeFileError("Một ô Excel vượt quá giới hạn ký tự.")
                            if event == "end":
                                element.clear()
                except UnsafeFileError:
                    raise
                except Exception as exc:
                    raise UnsafeFileError("Danh sách chuỗi trong Excel không hợp lệ.") from exc

            bad_member = archive.testzip()
            if bad_member is not None:
                raise UnsafeFileError("Tệp Excel bị hỏng hoặc sai mã kiểm tra ZIP.")
    except UnsafeFileError:
        raise
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise UnsafeFileError("Không thể kiểm tra cấu trúc tệp Excel.") from exc


def _check_xls(path: Path) -> None:
    try:
        with path.open("rb") as stream:
            signature = stream.read(8)
        if signature != _XLS_OLE_SIGNATURE:
            raise UnsafeFileError("Tệp .xls không có chữ ký định dạng Excel hợp lệ.")

        import xlrd

        workbook = xlrd.open_workbook(filename=str(path), on_demand=True)
        try:
            if workbook.nsheets > MAX_XLSX_SHEETS:
                raise UnsafeFileError(f"Workbook vượt quá giới hạn {MAX_XLSX_SHEETS} trang tính.")
            total_cells = 0
            for sheet_index in range(workbook.nsheets):
                sheet = workbook.sheet_by_index(sheet_index)
                if sheet.nrows > MAX_DATA_ROWS + 1 or sheet.ncols > MAX_DATA_COLUMNS:
                    raise UnsafeFileError("Trang tính .xls vượt quá giới hạn dòng hoặc cột.")
                total_cells += sheet.nrows * sheet.ncols
                if total_cells > MAX_DATA_CELLS:
                    raise UnsafeFileError(f"Tệp Excel vượt quá giới hạn {MAX_DATA_CELLS:,} ô dữ liệu.")
        finally:
            workbook.release_resources()
    except UnsafeFileError:
        raise
    except Exception as exc:
        raise UnsafeFileError("Tệp .xls bị hỏng, mã hóa hoặc không phải workbook Excel hợp lệ.") from exc


def validate_uploaded_file(path: Path) -> str:
    """Validate extension, size, signature and bounded internal structure."""
    suffix = _check_common_file(path)
    if suffix == ".csv":
        _check_csv(path)
    elif suffix == ".xlsx":
        _check_xlsx(path)
    elif suffix == ".xls":
        _check_xls(path)
    else:
        raise UnsafeFileError("Chỉ chấp nhận tệp .xlsx, .xls hoặc .csv.")
    return suffix


def validate_dataframe_limits(dataframe) -> None:
    rows, columns = dataframe.shape
    if rows > MAX_DATA_ROWS:
        raise UnsafeFileError(f"Tệp vượt quá giới hạn {MAX_DATA_ROWS:,} dòng dữ liệu.")
    if columns > MAX_DATA_COLUMNS:
        raise UnsafeFileError(f"Tệp vượt quá giới hạn {MAX_DATA_COLUMNS} cột.")
    if rows * columns > MAX_DATA_CELLS:
        raise UnsafeFileError(f"Tệp vượt quá giới hạn {MAX_DATA_CELLS:,} ô dữ liệu.")

    for column_name in dataframe.columns:
        if len(str(column_name)) > MAX_CELL_CHARS:
            raise UnsafeFileError("Tên cột vượt quá giới hạn ký tự cho phép.")
    for column in dataframe.columns:
        values = dataframe[column]
        for value in values:
            if isinstance(value, str) and len(value) > MAX_CELL_CHARS:
                raise UnsafeFileError("Một ô dữ liệu vượt quá giới hạn ký tự cho phép.")
