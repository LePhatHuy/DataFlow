@echo off
setlocal
cd /d "%~dp0"

where docker >nul 2>nul
if errorlevel 1 (
    echo [LOI] Khong tim thay Docker CLI. Hay mo Docker Desktop va kiem tra cai dat.
    exit /b 1
)

docker info >nul 2>nul
if errorlevel 1 (
    echo [LOI] Docker Engine chua san sang. Hay mo Docker Desktop va doi den khi Engine chay.
    exit /b 1
)

if not exist ".env.docker" (
    copy ".env.docker.local.example" ".env.docker" >nul
    echo Da tao .env.docker cho kiem thu local.
)

docker compose config -q
if errorlevel 1 (
    echo [LOI] Cau hinh Docker Compose khong hop le.
    exit /b 1
)

docker compose up -d --build web
if errorlevel 1 exit /b 1

echo.
echo DataFlow Docker dang khoi dong. Kiem tra bang: docker compose ps
echo Truy cap local: http://127.0.0.1:8000
endlocal
