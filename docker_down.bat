@echo off
setlocal
cd /d "%~dp0"
docker compose down
if errorlevel 1 exit /b 1
echo Da dung DataFlow. Volume du lieu van duoc giu lai.
echo KHONG dung 'docker compose down -v' neu ban chua sao luu du lieu.
endlocal
