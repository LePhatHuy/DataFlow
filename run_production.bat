@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [LOI] Khong tim thay moi truong Python .venv.
    echo Hay chay setup.bat truoc.
    pause
    exit /b 1
)

if not exist ".env" (
    echo [LOI] Chua co tep .env.
    echo Hay tao .env tu .env.production.example va dien day du gia tri.
    pause
    exit /b 1
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 exit /b 1

REM Read the trusted proxy allowlist from the validated application config.
set "DATAFLOW_PROXY_ARGS="
for /f "delims=" %%I in ('python -c "from app.config import TRUSTED_PROXY_IPS; print(','.join(TRUSTED_PROXY_IPS))"') do set "DATAFLOW_PROXY_ARGS=%%I"
if not defined DATAFLOW_PROXY_ARGS (
    echo [LOI] Khong doc duoc DATAFLOW_TRUSTED_PROXY_IPS tu cau hinh.
    pause
    exit /b 1
)

python -c "from app.config import APP_ENV; assert APP_ENV == 'production', 'DATAFLOW_ENV phai la production'"
if errorlevel 1 (
    echo [LOI] Cau hinh production khong hop le. Hay kiem tra tep .env.
    pause
    exit /b 1
)

echo DataFlow dang khoi dong o che do PRODUCTION.
echo Backend chi lang nghe tren 127.0.0.1:8000. Reverse proxy phai nam tren cung may va dung IP duoc tin cay.
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips=%DATAFLOW_PROXY_ARGS% --no-server-header

endlocal
