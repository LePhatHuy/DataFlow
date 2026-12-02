"""Kiem thu tich hop cho Do An 2 - chi dung thu vien san co trong du an.

Chay tu thu muc goc bang: python tests\\kiem_thu_tich_hop.py
Script khoi dong mot Uvicorn tam tren cong ngau nhien, kiem tra luong API,
roi xoa cac ban ghi/tap tin kiem thu do chinh no tao ra.
"""
from __future__ import annotations

import io
import asyncio
import json
import os
import re
import tempfile
import urllib.parse
import http.cookiejar
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from uuid import uuid4

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Run tests against an isolated temporary database and folders. Never touch
# the developer's real database, uploads, or exports.
TEST_RUNTIME = Path(tempfile.mkdtemp(prefix="dataflow-integration-"))
os.environ["DATAFLOW_ENV"] = "test"
os.environ["DATAFLOW_SECRET_KEY"] = "integration-test-secret-key-not-for-production-2026"
os.environ["DATAFLOW_COOKIE_SECURE"] = "false"
os.environ["DATAFLOW_DATABASE_PATH"] = str(TEST_RUNTIME / "test.db")
os.environ["DATAFLOW_UPLOAD_DIR"] = str(TEST_RUNTIME / "uploads")
os.environ["DATAFLOW_EXPORT_DIR"] = str(TEST_RUNTIME / "exports")

from app.config import DATABASE_PATH, EXPORT_DIR, UPLOAD_DIR  # noqa: E402
from app.auth import hash_password  # noqa: E402
from app.database import init_db, create_user_record  # noqa: E402
from app.file_security import UnsafeFileError, resolve_upload_path  # noqa: E402
from app.request_limits import UploadRequestSizeLimitMiddleware  # noqa: E402

init_db()
TEST_USERNAME = "dataflow_test_admin"
TEST_PASSWORD = "TestPassword!2026#Strong"
TEST_USER_ID = create_user_record(TEST_USERNAME, hash_password(TEST_PASSWORD), is_admin=True)
SECOND_USERNAME = "dataflow_test_user2"
SECOND_PASSWORD = "SecondPassword!2026#Strong"
SECOND_USER_ID = create_user_record(SECOND_USERNAME, hash_password(SECOND_PASSWORD), is_admin=False)


class IntegrationRun:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.base_url = ""
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookie_jar))
        self.csrf_token = ""
        self.uploaded_ids: list[int] = []
        self.export_ids: list[str] = []
        self.report_ids: list[str] = []
        self.checks = 0
        self.failures: list[str] = []

    def check(self, condition: bool, message: str) -> None:
        self.checks += 1
        if condition:
            print(f"[PASS] {message}")
        else:
            self.failures.append(message)
            print(f"[FAIL] {message}")

    def start_server(self) -> None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.base_url = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 25
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(
                    "Uvicorn dung som. Hay kiem tra thu vien trong .venv va chay run.bat de xem loi chi tiet."
                )
            try:
                status, payload, _ = self.request("/api/health")
                if status == 200 and json.loads(payload).get("status") == "ok":
                    self.login()
                    return
            except Exception:
                pass
            time.sleep(0.3)
        raise RuntimeError("Het thoi gian cho backend san sang (25 giay).")

    def request(self, path: str, method: str = "GET", body: bytes | None = None,
                headers: dict[str, str] | None = None) -> tuple[int, bytes, dict[str, str]]:
        request_headers = dict(headers or {})
        if method.upper() in {"POST", "PUT", "PATCH", "DELETE"} and self.csrf_token:
            request_headers.setdefault("X-CSRF-Token", self.csrf_token)
        req = urllib.request.Request(self.base_url + path, data=body, method=method, headers=request_headers)
        try:
            with self.opener.open(req, timeout=30) as response:
                return response.status, response.read(), {key.lower(): value for key, value in response.headers.items()}
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), {key.lower(): value for key, value in exc.headers.items()}

    def login(self) -> None:
        status, body, _ = self.request("/login")
        html = body.decode("utf-8", errors="replace")
        match = re.search(r'name="csrf_token" value="([^"]+)"', html)
        if status != 200 or not match:
            raise RuntimeError("Khong lay duoc CSRF token tren trang dang nhap.")
        form = urllib.parse.urlencode({
            "username": TEST_USERNAME,
            "password": TEST_PASSWORD,
            "csrf_token": match.group(1),
        }).encode("utf-8")
        status, body, _ = self.request("/login", "POST", form, {"Content-Type": "application/x-www-form-urlencoded"})
        html = body.decode("utf-8", errors="replace")
        csrf_match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
        if status != 200 or not csrf_match:
            raise RuntimeError("Dang nhap tai khoan kiem thu that bai.")
        self.csrf_token = csrf_match.group(1)

    def request_json(self, path: str, method: str = "GET", payload: dict | None = None):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {} if body is None else {"Content-Type": "application/json"}
        status, raw, response_headers = self.request(path, method, body, headers)
        try:
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
        except json.JSONDecodeError:
            parsed = {"raw": raw[:400].decode("utf-8", errors="replace")}
        return status, parsed, response_headers, raw

    def upload(self, filename: str, content: bytes, content_type: str = "text/csv"):
        boundary = "----DoAn2Smoke" + uuid4().hex
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("ascii")
        return self.request(
            "/api/upload", "POST", body,
            {"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )

    def download_xlsx(self, path: str):
        status, body, headers = self.request(path)
        self.check(status == 200, f"Tai xuong workbook tu {path}")
        self.check(
            "spreadsheetml.sheet" in headers.get("content-type", ""),
            "Phan hoi tai xuong co Content-Type XLSX",
        )
        workbook = load_workbook(io.BytesIO(body), data_only=True)
        return workbook

    def run_checks(self) -> None:
        # Authentication, CSRF and ownership boundaries.
        status, me, _, _ = self.request_json("/api/auth/me")
        self.check(status == 200 and me.get("username") == TEST_USERNAME, "Dang nhap tao phien va tra ve tai khoan hien tai")
        unauth_opener = urllib.request.build_opener()
        try:
            unauth_req = urllib.request.Request(self.base_url + "/api/files")
            with unauth_opener.open(unauth_req, timeout=10) as response:
                unauth_status = response.status
        except urllib.error.HTTPError as exc:
            unauth_status = exc.code
        self.check(unauth_status == 401, "Tu choi API du lieu khi chua dang nhap")

        # Health and UI/static pages.
        status, health, _, _ = self.request_json("/api/health")
        self.check(status == 200 and health.get("status") == "ok", "GET /api/health tra ve OK")
        status, html, _ = self.request("/")
        html_text = html.decode("utf-8", errors="replace")
        self.check(status == 200 and "Excel Data Cleaner" in html_text, "Trang chu hien thi duoc")
        self.check("backendStatus" in html_text and "quick-nav" in html_text, "Giao dien co trang thai backend va dieu huong nhanh")
        status, css, _ = self.request("/static/style.css")
        self.check(status == 200 and b"@media print" in css, "Tep CSS duoc phuc vu va co che do in")
        status, js, _ = self.request("/static/app.js")
        self.check(status == 200 and b"checkBackendStatus" in js, "Tep JavaScript duoc phuc vu va co kiem tra backend")

        # Rejected extension and empty file.
        bad_status, bad_body, _ = self.upload("stage6_bad.txt", b"not an excel file", "text/plain")
        self.check(bad_status == 400, "Tu choi dinh dang tep khong duoc ho tro")
        empty_status, _, _ = self.upload("stage6_empty.csv", b"", "text/csv")
        self.check(empty_status == 400, "Tu choi tep rong")

        sample_path = ROOT / "sample_data" / "du_lieu_mau.csv"
        sample_bytes = sample_path.read_bytes()
        unique = uuid4().hex[:8]
        upload_status, upload_raw, upload_headers = self.upload(f"stage6_test_{unique}.csv", sample_bytes)
        upload_data = json.loads(upload_raw.decode("utf-8"))
        self.check(upload_status == 200, "Tai len CSV mau thanh cong")
        file_id = int(upload_data["file_id"])
        self.uploaded_ids.append(file_id)
        self.check(upload_data["row_count"] == 5 and upload_data["column_count"] == 5, "Backend nhan dung 5 dong va 5 cot")

        # A state-changing request without the CSRF header must be rejected.
        csrf_payload = json.dumps({"group_by": "LoaiSP", "aggregation": "count", "value_column": None, "top_n": 10}).encode("utf-8")
        csrf_req = urllib.request.Request(
            self.base_url + f"/api/files/{file_id}/aggregate",
            data=csrf_payload,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with self.opener.open(csrf_req, timeout=10) as response:
                csrf_status = response.status
        except urllib.error.HTTPError as exc:
            csrf_status = exc.code
        self.check(csrf_status == 403, "Tu choi thao tac POST neu thieu CSRF token")

        # A second account must not be able to access the first account's file.
        second_jar = http.cookiejar.CookieJar()
        second_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(second_jar))
        second_login_page = second_opener.open(self.base_url + "/login", timeout=10).read().decode("utf-8", errors="replace")
        second_csrf = re.search(r'name="csrf_token" value="([^"]+)"', second_login_page)
        second_form = urllib.parse.urlencode({
            "username": SECOND_USERNAME,
            "password": SECOND_PASSWORD,
            "csrf_token": second_csrf.group(1) if second_csrf else "",
        }).encode("utf-8")
        second_req = urllib.request.Request(
            self.base_url + "/login", data=second_form, method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with second_opener.open(second_req, timeout=10) as second_response:
            second_login_html = second_response.read().decode("utf-8", errors="replace")
        second_meta = re.search(r'<meta name="csrf-token" content="([^"]+)"', second_login_html)
        self.check(bool(second_meta), "Tai khoan thu hai dang nhap thanh cong")
        cross_req = urllib.request.Request(self.base_url + f"/api/files/{file_id}/preview")
        try:
            with second_opener.open(cross_req, timeout=10) as response:
                cross_status = response.status
        except urllib.error.HTTPError as exc:
            cross_status = exc.code
        self.check(cross_status == 404, "Cach ly tep giua hai tai khoan")
        second_history_req = urllib.request.Request(self.base_url + "/api/files")
        with second_opener.open(second_history_req, timeout=10) as second_history_response:
            second_history = json.loads(second_history_response.read().decode("utf-8"))
        self.check(len(second_history.get("files", [])) == 0, "Lich su tep chi hien thi du lieu cua tai khoan hien tai")

        # Excel XLSX upload, generated in memory (no extra fixture required).
        from openpyxl import Workbook
        excel_workbook = Workbook()
        excel_sheet = excel_workbook.active
        excel_sheet.append(["MaSP", "TenSP", "LoaiSP", "SoLuong", "DonGia"])
        excel_sheet.append(["XLSX01", "San pham kiem thu", "Nhom test", 3, 15000])
        excel_buffer = io.BytesIO()
        excel_workbook.save(excel_buffer)
        excel_workbook.close()
        xlsx_name = f"stage6_test_{unique}.xlsx"
        xlsx_status, xlsx_raw, _ = self.upload(
            xlsx_name,
            excel_buffer.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        xlsx_upload = json.loads(xlsx_raw.decode("utf-8"))
        self.check(xlsx_status == 200 and xlsx_upload.get("file_type") == "XLSX", "Tai len tep XLSX thanh cong")
        if xlsx_status == 200:
            xlsx_id = int(xlsx_upload["file_id"])
            self.uploaded_ids.append(xlsx_id)
            xlsx_preview_status, xlsx_preview, _, _ = self.request_json(f"/api/files/{xlsx_id}/preview")
            self.check(xlsx_preview_status == 200 and xlsx_preview["total_rows"] == 1, "Doc va xem truoc noi dung XLSX dung")

        # History and preview.
        preview_status, preview, _, _ = self.request_json(f"/api/files/{file_id}/preview")
        self.check(preview_status == 200 and preview["total_rows"] == 5 and preview["total_columns"] == 5,
                   "Xem truoc du lieu dung")
        self.check(preview.get("columns", [None])[2] == "LoaiSP", "Ten cot duoc doc dung")
        history_status, history, _, _ = self.request_json("/api/files")
        self.check(history_status == 200 and any(int(item["id"]) == file_id for item in history.get("files", [])),
                   "Lich su ghi nhan tep vua tai")

        # Data-quality endpoint.
        analysis_status, analysis, _, _ = self.request_json(f"/api/files/{file_id}/analyze")
        self.check(analysis_status == 200 and "missing" in analysis and "duplicates" in analysis and "invalid" in analysis,
                   "Phan tich chat luong tra ve 3 nhom loi")

        # Aggregation options + count + sum/mean.
        options_status, options, _, _ = self.request_json(f"/api/files/{file_id}/aggregate-options")
        self.check(options_status == 200 and "LoaiSP" in options.get("columns", []), "Lay danh sach cot de tong hop")
        self.check(all(col in options.get("numeric_columns", []) for col in ["SoLuong", "DonGia"]),
                   "Nhan dien cot so luong va don gia")
        aggregate_payload = {"group_by": "LoaiSP", "aggregation": "count", "value_column": None, "top_n": 10}
        agg_status, agg, _, _ = self.request_json(f"/api/files/{file_id}/aggregate", "POST", aggregate_payload)
        self.check(agg_status == 200 and agg.get("total_groups") == 3, "Tong hop dem theo 3 nhom san pham")
        count_values = {item["group"]: item["value"] for item in agg.get("data", [])}
        self.check(count_values.get("Dép nam") == 2 and count_values.get("Dép nữ") == 2 and count_values.get("Dép trẻ em") == 1,
                   "So dong moi nhom chinh xac")
        sum_payload = {"group_by": "LoaiSP", "aggregation": "sum", "value_column": "SoLuong", "top_n": 10}
        sum_status, sum_result, _, _ = self.request_json(f"/api/files/{file_id}/aggregate", "POST", sum_payload)
        sum_values = {item["group"]: item["value"] for item in sum_result.get("data", [])}
        self.check(sum_status == 200 and sum_values.get("Dép nữ") == 27 and sum_values.get("Dép nam") == 18,
                   "Tong SoLuong theo nhom chinh xac")
        invalid_group_payload = {"group_by": "CotKhongTonTai", "aggregation": "count", "value_column": None, "top_n": 10}
        invalid_group_status, _, _, _ = self.request_json(f"/api/files/{file_id}/aggregate", "POST", invalid_group_payload)
        self.check(invalid_group_status == 400, "Chan phep tong hop voi ten cot khong ton tai")

        # Cleaning and downloaded XLSX.
        clean_payload = {"missing_strategy": "keep", "remove_duplicates": True, "invalid_strategy": "blank"}
        clean_status, clean_result, _, _ = self.request_json(f"/api/files/{file_id}/clean", "POST", clean_payload)
        self.check(clean_status == 200 and clean_result.get("summary", {}).get("final_rows") == 5,
                   "Lam sach CSV mau va giu du 5 dong")
        export_id = clean_result.get("export_id")
        if export_id:
            self.export_ids.append(export_id)
            clean_book = self.download_xlsx(f"/api/exports/{export_id}")
            self.check(clean_book.sheetnames == ["Du lieu lam sach"], "Workbook lam sach co dung trang tinh")
            clean_book.close()
            try:
                with second_opener.open(self.base_url + f"/api/exports/{export_id}", timeout=10) as response:
                    cross_export_status = response.status
            except urllib.error.HTTPError as exc:
                cross_export_status = exc.code
            self.check(cross_export_status == 404, "Tai khoan khac khong tai duoc file Excel da lam sach")

        # Statistics workbook: five named sheets, and chart exists.
        report_status, report, _, _ = self.request_json(f"/api/files/{file_id}/report", "POST", aggregate_payload)
        self.check(report_status == 200 and len(report.get("sheets", [])) == 5, "Tao bao cao thong ke gom 5 trang tinh")
        report_id = report.get("report_id")
        if report_id:
            self.report_ids.append(report_id)
            report_book = self.download_xlsx(f"/api/reports/{report_id}")
            expected_sheets = ["Tong_quan", "Bang_tong_hop", "Du_lieu_goc", "Chat_luong_du_lieu", "Goi_y_bao_cao"]
            self.check(report_book.sheetnames == expected_sheets, "Ten 5 trang tinh dung theo thiet ke")
            self.check(len(report_book["Bang_tong_hop"]._charts) >= 1, "Bao cao Excel co bieu do")
            self.check(report_book["Du_lieu_goc"].max_row == 9 and report_book["Du_lieu_goc"]["A4"].value == "MaSP", "Trang du lieu goc co dong tieu de va du 5 dong du lieu")
            report_book.close()
            try:
                with second_opener.open(self.base_url + f"/api/reports/{report_id}", timeout=10) as response:
                    cross_report_status = response.status
            except urllib.error.HTTPError as exc:
                cross_report_status = exc.code
            self.check(cross_report_status == 404, "Tai khoan khac khong tai duoc bao cao Excel")

        # Data-quality fixture includes missing, duplicated and invalid values.
        quality_path = ROOT / "sample_data" / "du_lieu_kiem_thu_chat_luong.csv"
        if quality_path.exists():
            q_status, q_raw, _ = self.upload(f"stage6_quality_{unique}.csv", quality_path.read_bytes())
            q_data = json.loads(q_raw.decode("utf-8"))
            self.check(q_status == 200, "Tai len tep mau co loi chat luong")
            q_id = int(q_data["file_id"])
            self.uploaded_ids.append(q_id)
            qs, qr, _, _ = self.request_json(f"/api/files/{q_id}/analyze")
            self.check(qs == 200 and qr["missing"]["total_missing_cells"] > 0,
                       "Nhan dien duoc o thieu trong tep mau loi")
            self.check(qs == 200 and qr["duplicates"]["duplicate_excess_count"] > 0,
                       "Nhan dien duoc dong trung trong tep mau loi")
            self.check(qs == 200 and qr["invalid"]["total_invalid_cells"] > 0,
                       "Nhan dien duoc gia tri sai dinh dang trong tep mau loi")

        missing_status, _, _, _ = self.request_json("/api/files/999999999/preview")
        self.check(missing_status == 404, "API tra ve 404 cho ma tep khong ton tai")

        # Phase 7.2: content signatures, spreadsheet resource caps, path safety,
        # and Excel formula-injection protection.
        fake_xlsx_status, _, _ = self.upload("fake_workbook.xlsx", b"this is not a zip workbook")
        self.check(fake_xlsx_status == 400, "Tu choi tep XLSX gia mao khong co chu ky ZIP")

        fake_xls_status, _, _ = self.upload("fake_workbook.xls", b"not an OLE workbook")
        self.check(fake_xls_status == 400, "Tu choi tep XLS gia mao khong co chu ky OLE")

        nul_csv_status, _, _ = self.upload("binary_content.csv", b"A,B\n1,2\x00\n")
        self.check(nul_csv_status == 400, "Tu choi CSV co byte NUL/binary")

        wide_csv = (",".join(f"C{i}" for i in range(101)) + "\n" + ",".join("x" for _ in range(101)) + "\n").encode("utf-8")
        wide_status, _, _ = self.upload("too_many_columns.csv", wide_csv)
        self.check(wide_status == 400, "Tu choi CSV vuot gioi han so cot")

        tall_csv = ("Code\n" + ("row\n" * 50_001)).encode("utf-8")
        tall_status, _, _ = self.upload("too_many_rows.csv", tall_csv)
        self.check(tall_status == 400, "Tu choi CSV vuot gioi han so dong")

        long_cell_csv = ("Code\n" + ("x" * 32_768) + "\n").encode("utf-8")
        long_cell_status, _, _ = self.upload("oversized_cell.csv", long_cell_csv)
        self.check(long_cell_status == 400, "Tu choi CSV co mot o vuot gioi han ky tu")

        zipbomb_buffer = io.BytesIO()
        with zipfile.ZipFile(zipbomb_buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            archive.writestr("[Content_Types].xml", "<Types></Types>")
            archive.writestr("xl/workbook.xml", "<workbook></workbook>")
            archive.writestr(
                "xl/worksheets/sheet1.xml",
                "<worksheet><sheetData>" + ("A" * (2 * 1024 * 1024)) + "</sheetData></worksheet>",
            )
        zipbomb_status, _, _ = self.upload("compressed_bomb.xlsx", zipbomb_buffer.getvalue())
        self.check(zipbomb_status == 400, "Tu choi XLSX co ty le nen bat thuong")

        try:
            resolve_upload_path(UPLOAD_DIR, "../outside.csv")
            traversal_blocked = False
        except UnsafeFileError:
            traversal_blocked = True
        self.check(traversal_blocked, "Chan duong dan path traversal trong ten tep luu tru")

        async def check_upload_request_middleware():
            async def never_called_app(scope, receive, send):
                raise AssertionError("Request body limit middleware should reject before calling the app")

            messages = []
            async def fake_receive():
                return {"type": "http.request", "body": b"", "more_body": False}
            async def fake_send(message):
                messages.append(message)

            scope = {
                "type": "http",
                "method": "POST",
                "path": "/api/upload",
                "headers": [(b"content-length", b"1024")],
            }
            middleware = UploadRequestSizeLimitMiddleware(never_called_app, max_bytes=512)
            await middleware(scope, fake_receive, fake_send)
            return any(message.get("type") == "http.response.start" and message.get("status") == 413 for message in messages)

        request_limit_blocked = asyncio.run(check_upload_request_middleware())
        self.check(request_limit_blocked, "Middleware tu choi Content-Length vuot gioi han request")

        formula_csv = b"MaSP,TenSP\nF001,=1+1\n"
        formula_upload_status, formula_raw, _ = self.upload("formula_text.csv", formula_csv)
        formula_upload = json.loads(formula_raw.decode("utf-8")) if formula_raw else {}
        self.check(formula_upload_status == 200, "Chap nhan CSV co chuoi cong thuc nhu du lieu van ban")
        if formula_upload_status == 200:
            formula_file_id = int(formula_upload["file_id"])
            self.uploaded_ids.append(formula_file_id)
            formula_clean_status, formula_clean, _, _ = self.request_json(
                f"/api/files/{formula_file_id}/clean",
                "POST",
                {"missing_strategy": "keep", "remove_duplicates": False, "invalid_strategy": "keep"},
            )
            formula_export_id = formula_clean.get("export_id")
            self.check(formula_clean_status == 200 and bool(formula_export_id),
                       "Lam sach CSV co chuoi cong thuc tao workbook thanh cong")
            if formula_export_id:
                self.export_ids.append(formula_export_id)
                formula_download_status, formula_bytes, _ = self.request(f"/api/exports/{formula_export_id}")
                formula_is_text = False
                if formula_download_status == 200:
                    formula_book = load_workbook(io.BytesIO(formula_bytes), data_only=False)
                    formula_cell = formula_book[formula_book.sheetnames[0]]["B2"]
                    formula_is_text = formula_cell.value == "=1+1" and formula_cell.data_type == "s"
                    formula_book.close()
                self.check(formula_is_text, "Xuat Excel giu chuoi bat dau bang dau bang o dang van ban, khong phai cong thuc")

            formula_report_status, formula_report, _, _ = self.request_json(
                f"/api/files/{formula_file_id}/report",
                "POST",
                {"group_by": "MaSP", "aggregation": "count", "value_column": None, "top_n": 10},
            )
            formula_report_id = formula_report.get("report_id")
            self.check(formula_report_status == 200 and bool(formula_report_id),
                       "Tao bao cao thong ke tu CSV co chuoi cong thuc thanh cong")
            if formula_report_id:
                self.report_ids.append(formula_report_id)
                report_download_status, report_bytes, _ = self.request(f"/api/reports/{formula_report_id}")
                report_formula_is_text = False
                if report_download_status == 200:
                    report_book = load_workbook(io.BytesIO(report_bytes), data_only=False)
                    source_cell = report_book["Du_lieu_goc"]["B5"]
                    report_formula_is_text = source_cell.value == "=1+1" and source_cell.data_type == "s"
                    report_book.close()
                self.check(report_formula_is_text, "Bao cao thong ke giu chuoi cong thuc nguoi dung o dang van ban")

        oversized_content = b"A,B\n1,2\n" + (b"x" * (10 * 1024 * 1024))
        oversized_status, _, _ = self.upload("oversized.csv", oversized_content)
        self.check(oversized_status == 413, "Tu choi tep vuot gioi han dung luong upload")

        logout_form = urllib.parse.urlencode({"csrf_token": self.csrf_token}).encode("utf-8")
        logout_status, _, _ = self.request(
            "/logout", "POST", logout_form,
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        protected_after_logout, _, _, _ = self.request_json("/api/files")
        self.check(logout_status == 200 and protected_after_logout == 401,
                   "Dang xuat huy phien va chan truy cap API")

    def cleanup(self) -> None:
        # Remove only upload rows/files whose IDs were created by this script.
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                conn.row_factory = sqlite3.Row
                for file_id in self.uploaded_ids:
                    row = conn.execute("SELECT stored_name FROM uploaded_files WHERE id = ?", (file_id,)).fetchone()
                    if row:
                        (UPLOAD_DIR / row["stored_name"]).unlink(missing_ok=True)
                        conn.execute("DELETE FROM uploaded_files WHERE id = ?", (file_id,))
        except Exception as exc:
            print(f"[WARN] Khong don dep duoc mot so ban ghi kiem thu: {exc}")
        for export_id in self.export_ids:
            (EXPORT_DIR / f"{export_id}.xlsx").unlink(missing_ok=True)
        for report_id in self.report_ids:
            (EXPORT_DIR / f"report_{report_id}.xlsx").unlink(missing_ok=True)
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                for export_id in self.export_ids:
                    conn.execute("DELETE FROM generated_exports WHERE export_id = ?", (export_id,))
                for report_id in self.report_ids:
                    conn.execute("DELETE FROM generated_exports WHERE export_id = ?", (report_id,))
        except Exception as exc:
            print(f"[WARN] Khong don dep duoc metadata export kiem thu: {exc}")

    def stop_server(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)

    def run(self) -> int:
        try:
            self.start_server()
            self.run_checks()
        except Exception as exc:
            self.failures.append(str(exc))
            print(f"[ERROR] {exc}")
        finally:
            self.cleanup()
            self.stop_server()

        print("\n========== KET QUA KIEM THU ==========")
        print(f"So phep kiem tra: {self.checks}")
        print(f"Dat: {self.checks - len(self.failures)}")
        print(f"Loi: {len(self.failures)}")
        if self.failures:
            print("Can xu ly:")
            for failure in self.failures:
                print(f" - {failure}")
            return 1
        print("Tat ca kiem tra da dat. Cac tep/ban ghi duoc tao boi bai test da duoc don dep.")
        return 0


if __name__ == "__main__":
    import shutil
    exit_code = IntegrationRun().run()
    shutil.rmtree(TEST_RUNTIME, ignore_errors=True)
    raise SystemExit(exit_code)
