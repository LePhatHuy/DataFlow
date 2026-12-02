@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Chua co moi truong ao. Hay chay setup.bat truoc.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python -m uvicorn app.main:app --reload
pause
