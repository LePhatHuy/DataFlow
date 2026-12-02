@echo off
setlocal
cd /d "%~dp0"

echo KIEM TRA DU LIEU SQLITE VA TEP DA CO...
echo Hay chac chan da dung run.bat/Uvicorn va khong con tien trinh nao dang ghi vao excel_web.db.
if not exist "excel_web.db" (
    echo [LOI] Khong tim thay excel_web.db tai thu muc goc.
    echo Neu DATAFLOW_DATABASE_PATH trong .env dang tro den noi khac, can dieu chinh script nay truoc khi chay.
    exit /b 1
)

docker volume create dataflow_data >nul
if errorlevel 1 exit /b 1

echo Dang sao chep database, uploads va exports vao Docker volume...
docker run --rm -v dataflow_data:/data -v "%cd%":/project alpine:3.22 sh -c "set -eu; if [ -f /data/excel_web.db ]; then echo 'Volume da co database; tu choi ghi de.' >&2; exit 20; fi; mkdir -p /data/uploads /data/exports; for f in excel_web.db excel_web.db-wal excel_web.db-shm; do if [ -f /project/$f ]; then cp -p /project/$f /data/$f; fi; done; if [ -d /project/uploads ]; then cp -a /project/uploads/. /data/uploads/; fi; if [ -d /project/exports ]; then cp -a /project/exports/. /data/exports/; fi; chown -R 10001:10001 /data"
if errorlevel 1 (
    echo [LOI] Khong the migrate. Du lieu goc khong bi xoa. Kiem tra volume truoc khi thu lai.
    exit /b 1
)

echo [PASS] Da copy du lieu sang volume dataflow_data. Du lieu goc van duoc giu nguyen.
echo Tiep theo chay docker_up.bat.
endlocal
