@echo off
setlocal
cd /d "%~dp0"

echo [1/3] Kiem tra trang thai container...
docker compose ps
if errorlevel 1 exit /b 1

echo.
echo [2/3] Kiem tra API health...
curl.exe --fail --silent --show-error http://127.0.0.1:8000/api/health
if errorlevel 1 (
    echo [FAIL] Khong truy cap duoc API health.
    exit /b 1
)

echo.
echo [3/3] Kiem tra trang dang nhap...
curl.exe --fail --silent --show-error --location http://127.0.0.1:8000/login >nul
if errorlevel 1 (
    echo [FAIL] Trang dang nhap khong phan hoi HTTP 200.
    exit /b 1
)

echo [PASS] Container DataFlow phan hoi API va trang dang nhap.
endlocal
