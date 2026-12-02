@echo off
cd /d "%~dp0"
echo === Tao moi truong ao Python ===
py -3.14 -m venv .venv
if errorlevel 1 (
  echo Khong tao duoc moi truong ao bang Python 3.14. Kiem tra lenh py -0p.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo Cai dat thu vien that bai. Hay xem loi o phia tren.
  pause
  exit /b 1
)
echo Cai dat thanh cong. Chay run.bat de khoi dong website.
pause
