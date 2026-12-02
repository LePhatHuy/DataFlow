from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4
import logging
import math
import re
import secrets
import hmac

import pandas as pd
from pydantic import BaseModel, Field
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.httpsredirect import HTTPSRedirectMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import (
    BASE_DIR,
    UPLOAD_DIR,
    EXPORT_DIR,
    MAX_UPLOAD_BYTES,
    MAX_UPLOAD_MB,
    PREVIEW_ROWS,
    SECRET_KEY,
    COOKIE_SECURE,
    SESSION_MAX_AGE_SECONDS,
    APP_ENV,
    ALLOWED_HOSTS,
)
from app.auth import (
    clear_login_failures,
    get_current_user,
    login_is_throttled,
    record_login_failure,
    verify_csrf,
    verify_password,
)
from app.analyzer import analyze_dataframe
from app.cleaner import clean_dataframe
from app.export_formatter import format_cleaned_workbook
from app.aggregator import aggregate_dataframe, get_numeric_columns
from app.report_builder import build_excel_report
from app.file_security import (
    UnsafeFileError,
    resolve_upload_path,
    resolve_export_path,
    validate_uploaded_file,
    validate_dataframe_limits,
    MAX_DATA_ROWS,
)
from app.request_limits import UploadRequestSizeLimitMiddleware
from app.database import (
    init_db,
    add_uploaded_file,
    get_uploaded_files,
    get_uploaded_file,
    add_generated_export,
    get_generated_export,
)

logger = logging.getLogger("dataflow")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    debug=False,
    title="DataFlow",
    description="Nền tảng xử lý, làm sạch, tổng hợp và trực quan hóa dữ liệu.",
    version="1.5.0",
    docs_url=None if APP_ENV == "production" else "/docs",
    redoc_url=None if APP_ENV == "production" else "/redoc",
    openapi_url=None if APP_ENV == "production" else "/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    session_cookie="dataflow_session",
    max_age=SESSION_MAX_AGE_SECONDS,
    same_site="lax",
    https_only=COOKIE_SECURE,
)
# Include multipart overhead, then enforce the exact file limit in the upload route.
app.add_middleware(
    UploadRequestSizeLimitMiddleware,
    max_bytes=MAX_UPLOAD_BYTES + 1024 * 1024,
    upload_path="/api/upload",
)

# In production, the app is expected to sit behind a trusted TLS-terminating
# reverse proxy. Uvicorn must trust forwarded headers only from that proxy.
# Middleware insertion order makes TrustedHostMiddleware run before HTTPS redirect.
if APP_ENV == "production":
    app.add_middleware(HTTPSRedirectMiddleware)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    if APP_ENV == "production":
        # Set HSTS only when production is explicitly configured to require HTTPS.
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.url.path.startswith("/api/") or request.url.path in {"/", "/login"}:
        response.headers["Cache-Control"] = "no-store"
    return response


templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "app" / "static")),
    name="static",
)

ALLOWED_EXTENSIONS = {".xlsx", ".xls", ".csv"}


class CleanOptions(BaseModel):
    missing_strategy: Literal["keep", "fill_numeric_median", "drop_rows"] = "keep"
    remove_duplicates: bool = True
    invalid_strategy: Literal["keep", "blank", "drop_rows"] = "blank"


class AggregationOptions(BaseModel):
    group_by: str = Field(min_length=1, max_length=200)
    aggregation: Literal["count", "sum", "mean"] = "count"
    value_column: str | None = None
    top_n: int = Field(default=10, ge=1, le=50)


def read_dataframe(file_path: Path) -> pd.DataFrame:
    """Validate an uploaded spreadsheet before parsing it with Pandas."""
    suffix = validate_uploaded_file(file_path)
    try:
        if suffix == ".csv":
            try:
                dataframe = pd.read_csv(
                    file_path,
                    encoding="utf-8-sig",
                    dtype=str,
                    keep_default_na=False,
                    nrows=MAX_DATA_ROWS + 1,
                )
            except UnicodeDecodeError:
                dataframe = pd.read_csv(
                    file_path,
                    encoding="cp1258",
                    dtype=str,
                    keep_default_na=False,
                    nrows=MAX_DATA_ROWS + 1,
                )
        elif suffix == ".xlsx":
            dataframe = pd.read_excel(
                file_path, engine="openpyxl", nrows=MAX_DATA_ROWS + 1
            )
        elif suffix == ".xls":
            dataframe = pd.read_excel(
                file_path, engine="xlrd", nrows=MAX_DATA_ROWS + 1
            )
        else:
            raise UnsafeFileError("Định dạng tệp không được hỗ trợ.")

        validate_dataframe_limits(dataframe)
        return dataframe
    except UnsafeFileError:
        raise
    except Exception as exc:
        logger.warning("Spreadsheet parsing failed for a validated upload", exc_info=True)
        raise ValueError("Không thể đọc tệp. Hãy kiểm tra định dạng và nội dung tệp.") from exc


def json_safe(value):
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
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def dataframe_preview(dataframe: pd.DataFrame) -> dict:
    preview = dataframe.head(PREVIEW_ROWS)
    return {
        "columns": [str(column) for column in preview.columns],
        "rows": [[json_safe(value) for value in row] for row in preview.itertuples(index=False, name=None)],
        "preview_count": int(len(preview)),
    }


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def login_page(request: Request, *, error: str = "", status_code: int = 200):
    token = request.session.get("csrf_token")
    if not token:
        token = new_csrf_token()
        request.session["csrf_token"] = token
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"csrf_token": token, "error": error},
        status_code=status_code,
    )


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    try:
        user = get_current_user(request)
    except HTTPException:
        return RedirectResponse(url="/login", status_code=303)

    token = request.session.get("csrf_token") or new_csrf_token()
    request.session["csrf_token"] = token
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "DataFlow",
            "csrf_token": token,
            "current_username": user["username"],
        },
    )


@app.get("/login", response_class=HTMLResponse)
async def login_page_get(request: Request):
    try:
        get_current_user(request)
        return RedirectResponse(url="/", status_code=303)
    except HTTPException:
        return login_page(request)


@app.post("/login", response_class=HTMLResponse)
async def login_page_post(
    request: Request,
    username: str = Form(..., max_length=32),
    password: str = Form(..., max_length=128),
    csrf_token: str = Form(...),
):
    expected = request.session.get("csrf_token", "")
    if not expected or not hmac.compare_digest(str(expected), csrf_token):
        return login_page(request, error="Phiên đăng nhập không hợp lệ. Hãy tải lại trang.", status_code=403)

    client_key = request.client.host if request.client else "unknown"
    if login_is_throttled(client_key):
        return login_page(
            request,
            error="Bạn đã thử đăng nhập quá nhiều lần. Vui lòng thử lại sau 15 phút.",
            status_code=429,
        )

    from app.database import get_user_by_username

    user = get_user_by_username(username.strip())
    password_ok = bool(user and verify_password(password, user["password_hash"]))
    if not password_ok:
        record_login_failure(client_key)
        return login_page(
            request,
            error="Tên đăng nhập hoặc mật khẩu không chính xác.",
            status_code=401,
        )

    clear_login_failures(client_key)
    request.session.clear()
    request.session["user_id"] = int(user["id"])
    request.session["csrf_token"] = new_csrf_token()
    return RedirectResponse(url="/", status_code=303)


@app.post("/logout")
async def logout(request: Request, csrf_token: str = Form(...)):
    get_current_user(request)
    expected = request.session.get("csrf_token", "")
    if not expected or not hmac.compare_digest(str(expected), csrf_token):
        raise HTTPException(status_code=403, detail="Yêu cầu không hợp lệ. Vui lòng tải lại trang.")
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


@app.get("/api/auth/me")
def auth_me(request: Request):
    user = get_current_user(request)
    return {"id": user["id"], "username": user["username"], "is_admin": bool(user["is_admin"])}


@app.get("/api/health")
def health_check():
    return {"status": "ok", "message": "Backend đang hoạt động"}


@app.post("/api/upload")
async def upload_file(request: Request, file: UploadFile = File(...)):
    user = get_current_user(request)
    verify_csrf(request)

    if not file.filename:
        raise HTTPException(status_code=400, detail="Bạn chưa chọn tệp.")

    raw_filename = file.filename.replace("\\", "/")
    original_name = Path(raw_filename).name
    original_name = "".join(ch for ch in original_name if ch.isprintable()).strip()[:180]
    if not original_name or original_name in {".", ".."}:
        raise HTTPException(status_code=400, detail="Tên tệp không hợp lệ.")
    suffix = Path(original_name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Chỉ chấp nhận tệp .xlsx, .xls hoặc .csv.")

    stored_name = f"{uuid4().hex}{suffix}"
    file_path = resolve_upload_path(UPLOAD_DIR, stored_name)
    size = 0

    try:
        # Exclusive creation prevents an unexpected overwrite, even in the
        # extremely unlikely event of a generated-name collision.
        with file_path.open("xb") as destination:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Dung lượng tệp không được vượt quá {MAX_UPLOAD_MB} MB.",
                    )
                destination.write(chunk)

        if size == 0:
            raise HTTPException(status_code=400, detail="Tệp đang trống.")

        dataframe = read_dataframe(file_path)
        uploaded_at = datetime.now().astimezone().isoformat(timespec="seconds")
        file_id = add_uploaded_file(
            original_name=original_name,
            stored_name=stored_name,
            file_type=suffix.lstrip(".").upper(),
            row_count=len(dataframe),
            column_count=len(dataframe.columns),
            uploaded_at=uploaded_at,
            owner_user_id=user["id"],
        )
        return {
            "message": "Tải tệp thành công.",
            "file_id": file_id,
            "filename": original_name,
            "file_type": suffix.lstrip(".").upper(),
            "row_count": len(dataframe),
            "column_count": len(dataframe.columns),
            "preview_rows": min(len(dataframe), PREVIEW_ROWS),
        }
    except HTTPException:
        file_path.unlink(missing_ok=True)
        raise
    except UnsafeFileError as exc:
        file_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        file_path.unlink(missing_ok=True)
        logger.exception("Upload failed")
        raise HTTPException(status_code=400, detail="Không thể xử lý tệp. Hãy kiểm tra định dạng và nội dung.") from exc
    finally:
        await file.close()


@app.get("/api/files")
def list_files(request: Request):
    user = get_current_user(request)
    return {"files": get_uploaded_files(user["id"])}


@app.get("/api/files/{file_id}/preview")
def preview_file(file_id: int, request: Request):
    user = get_current_user(request)
    file_info = get_uploaded_file(file_id, user["id"])
    if file_info is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp.")

    file_path = resolve_upload_path(UPLOAD_DIR, file_info["stored_name"])
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Tệp không còn tồn tại trên máy chủ.")
    try:
        dataframe = read_dataframe(file_path)
        return {
            "file_id": file_id,
            "filename": file_info["original_name"],
            "total_rows": len(dataframe),
            "total_columns": len(dataframe.columns),
            **dataframe_preview(dataframe),
        }
    except Exception as exc:
        logger.exception("Preview failed for owned file")
        raise HTTPException(status_code=400, detail="Không thể xem trước dữ liệu của tệp này.") from exc


@app.get("/api/files/{file_id}/analyze")
def analyze_file(file_id: int, request: Request):
    user = get_current_user(request)
    file_info = get_uploaded_file(file_id, user["id"])
    if file_info is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp.")
    file_path = resolve_upload_path(UPLOAD_DIR, file_info["stored_name"])
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Tệp không còn tồn tại trên máy chủ.")
    try:
        report = analyze_dataframe(read_dataframe(file_path))
        return {"file_id": file_id, "filename": file_info["original_name"], **report}
    except Exception as exc:
        logger.exception("Data analysis failed")
        raise HTTPException(status_code=400, detail="Không thể phân tích dữ liệu của tệp này.") from exc


@app.get("/api/files/{file_id}/aggregate-options")
def aggregation_options(file_id: int, request: Request):
    user = get_current_user(request)
    file_info = get_uploaded_file(file_id, user["id"])
    if file_info is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp.")
    source_path = resolve_upload_path(UPLOAD_DIR, file_info["stored_name"])
    if not source_path.is_file():
        raise HTTPException(status_code=404, detail="Tệp không còn tồn tại trên máy chủ.")
    try:
        dataframe = read_dataframe(source_path)
        return {
            "file_id": file_id,
            "filename": file_info["original_name"],
            "columns": [str(column) for column in dataframe.columns],
            "numeric_columns": get_numeric_columns(dataframe),
            "total_rows": int(len(dataframe)),
        }
    except Exception as exc:
        logger.exception("Aggregation options failed")
        raise HTTPException(status_code=400, detail="Không thể lấy danh sách cột của tệp này.") from exc


@app.post("/api/files/{file_id}/aggregate")
def aggregate_file(file_id: int, options: AggregationOptions, request: Request):
    user = get_current_user(request)
    verify_csrf(request)
    file_info = get_uploaded_file(file_id, user["id"])
    if file_info is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp.")
    source_path = resolve_upload_path(UPLOAD_DIR, file_info["stored_name"])
    if not source_path.is_file():
        raise HTTPException(status_code=404, detail="Tệp không còn tồn tại trên máy chủ.")
    try:
        dataframe = read_dataframe(source_path)
        report = aggregate_dataframe(
            dataframe,
            group_by=options.group_by,
            aggregation=options.aggregation,
            value_column=options.value_column,
            top_n=options.top_n,
        )
        return {"file_id": file_id, "filename": file_info["original_name"], **report}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Aggregation failed")
        raise HTTPException(status_code=400, detail="Không thể tổng hợp dữ liệu của tệp này.") from exc


@app.post("/api/files/{file_id}/report")
def create_statistics_report(file_id: int, options: AggregationOptions, request: Request):
    user = get_current_user(request)
    verify_csrf(request)
    file_info = get_uploaded_file(file_id, user["id"])
    if file_info is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp.")
    source_path = resolve_upload_path(UPLOAD_DIR, file_info["stored_name"])
    if not source_path.is_file():
        raise HTTPException(status_code=404, detail="Tệp nguồn không còn tồn tại trên máy chủ.")

    report_id = uuid4().hex
    report_path = resolve_export_path(EXPORT_DIR, f"report_{report_id}.xlsx")
    try:
        dataframe = read_dataframe(source_path)
        aggregation_report = aggregate_dataframe(
            dataframe,
            group_by=options.group_by,
            aggregation=options.aggregation,
            value_column=options.value_column,
            top_n=options.top_n,
        )
        quality_report = analyze_dataframe(dataframe)
        build_excel_report(
            report_path,
            source_filename=file_info["original_name"],
            dataframe=dataframe,
            aggregation=aggregation_report,
            quality=quality_report,
        )
        add_generated_export(report_id, user["id"], "report")
        return {
            "message": "Đã tạo báo cáo thống kê Excel.",
            "file_id": file_id,
            "report_id": report_id,
            "source_filename": file_info["original_name"],
            "download_url": f"/api/reports/{report_id}",
            "sheets": ["Tong_quan", "Bang_tong_hop", "Du_lieu_goc", "Chat_luong_du_lieu", "Goi_y_bao_cao"],
            "summary": {
                "source_rows": int(len(dataframe)),
                "source_columns": int(len(dataframe.columns)),
                "missing_cells": int(quality_report["missing"]["total_missing_cells"]),
                "duplicate_rows": int(quality_report["duplicates"]["duplicate_rows_count"]),
                "duplicate_excess_rows": int(quality_report["duplicates"]["duplicate_excess_count"]),
                "invalid_cells": int(quality_report["invalid"]["total_invalid_cells"]),
                "groups_in_report": int(len(aggregation_report["data"])),
                "total_groups": int(aggregation_report["total_groups"]),
            },
        }
    except ValueError as exc:
        report_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        report_path.unlink(missing_ok=True)
        logger.exception("Statistics report generation failed")
        raise HTTPException(status_code=400, detail="Không thể tạo báo cáo Excel cho tệp này.") from exc


@app.get("/api/reports/{report_id}")
def download_statistics_report(report_id: str, request: Request):
    user = get_current_user(request)
    if not re.fullmatch(r"[0-9a-f]{32}", report_id):
        raise HTTPException(status_code=400, detail="Mã báo cáo không hợp lệ.")
    export_info = get_generated_export(report_id, user["id"], "report")
    if export_info is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo đã xuất.")
    report_path = resolve_export_path(EXPORT_DIR, f"report_{report_id}.xlsx")
    if not report_path.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo đã xuất.")
    return FileResponse(
        path=report_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"bao_cao_thong_ke_{report_id[:8]}.xlsx",
    )


@app.post("/api/files/{file_id}/clean")
def clean_file(file_id: int, options: CleanOptions, request: Request):
    user = get_current_user(request)
    verify_csrf(request)
    file_info = get_uploaded_file(file_id, user["id"])
    if file_info is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp.")
    source_path = resolve_upload_path(UPLOAD_DIR, file_info["stored_name"])
    if not source_path.is_file():
        raise HTTPException(status_code=404, detail="Tệp gốc không còn tồn tại trên máy chủ.")

    export_id = uuid4().hex
    export_path = resolve_export_path(EXPORT_DIR, f"{export_id}.xlsx")
    try:
        source_dataframe = read_dataframe(source_path)
        cleaned_dataframe, summary = clean_dataframe(
            source_dataframe,
            missing_strategy=options.missing_strategy,
            remove_duplicates=options.remove_duplicates,
            invalid_strategy=options.invalid_strategy,
        )
        cleaned_dataframe.to_excel(
            export_path,
            index=False,
            sheet_name="Du lieu lam sach",
            engine="openpyxl",
        )
        format_cleaned_workbook(export_path)
        add_generated_export(export_id, user["id"], "cleaned")
        return {
            "message": "Đã làm sạch dữ liệu và tạo tệp Excel mới.",
            "file_id": file_id,
            "source_filename": file_info["original_name"],
            "export_id": export_id,
            "download_url": f"/api/exports/{export_id}",
            "summary": summary,
            "preview": {
                "total_rows": int(len(cleaned_dataframe)),
                "total_columns": int(len(cleaned_dataframe.columns)),
                **dataframe_preview(cleaned_dataframe),
            },
        }
    except Exception as exc:
        export_path.unlink(missing_ok=True)
        logger.exception("Data cleaning failed")
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=400, detail="Không thể làm sạch dữ liệu của tệp này.") from exc


@app.get("/api/exports/{export_id}")
def download_cleaned_file(export_id: str, request: Request):
    user = get_current_user(request)
    if not re.fullmatch(r"[0-9a-f]{32}", export_id):
        raise HTTPException(status_code=400, detail="Mã tệp xuất không hợp lệ.")
    export_info = get_generated_export(export_id, user["id"], "cleaned")
    if export_info is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp đã xuất.")
    export_path = resolve_export_path(EXPORT_DIR, f"{export_id}.xlsx")
    if not export_path.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp đã xuất.")
    return FileResponse(
        path=export_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"du_lieu_da_lam_sach_{export_id[:8]}.xlsx",
    )
