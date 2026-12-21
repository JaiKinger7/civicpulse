@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.10 - 3.13 first, with "Add python.exe to PATH" ticked.
  pause
  exit /b 1
)

if not exist venv\Scripts\python.exe (
  echo Creating virtual environment - first run only...
  python -m venv venv
)

venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
  echo Package installation failed.
  pause
  exit /b 1
)

cd backend
..\venv\Scripts\python.exe -m pytest -v
echo.
pause
