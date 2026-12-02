@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Chua co moi truong ao .venv. Hay chay setup.bat truoc.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python tests\kiem_thu_tich_hop.py
set TEST_EXIT=%ERRORLEVEL%
echo.
if "%TEST_EXIT%"=="0" (
  echo KIEM THU HOAN TAT: tat ca ca kiem tra deu dat.
) else (
  echo KIEM THU CO LOI. Xem cac dong [FAIL] o phia tren.
)
pause
exit /b %TEST_EXIT%
