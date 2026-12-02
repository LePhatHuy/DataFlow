@echo off
setlocal
cd /d "%~dp0"

docker volume inspect dataflow_data >nul 2>nul
if errorlevel 1 (
    echo [LOI] Chua co volume dataflow_data. Hay chay docker_up.bat truoc.
    exit /b 1
)

echo Tam dung web de tao ban sao luu nhat quan...
docker compose stop web
if errorlevel 1 exit /b 1

docker run --rm -v dataflow_data:/source -v "%cd%":/backup alpine:3.22 sh -c "tar -czf /backup/dataflow-backup.tar.gz -C /source ."
set BACKUP_RESULT=%ERRORLEVEL%
docker compose start web >nul
if not "%BACKUP_RESULT%"=="0" (
    echo [LOI] Tao backup that bai.
    exit /b 1
)
echo [PASS] Da tao dataflow-backup.tar.gz. Hay luu ban sao nay o noi an toan.
endlocal
