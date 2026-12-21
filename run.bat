@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo Python was not found.
  echo Install Python 3.10 - 3.13 from https://www.python.org/downloads/
  echo During install, tick "Add python.exe to PATH". Then run this file again.
  pause
  exit /b 1
)

if not exist venv\Scripts\python.exe (
  echo Creating virtual environment - first run only...
  python -m venv venv
  if errorlevel 1 (
    echo Could not create the virtual environment.
    pause
    exit /b 1
  )
)

echo Installing / checking packages - first run takes a few minutes...
venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
  echo.
  echo Package installation failed. Check your internet connection and try again.
  pause
  exit /b 1
)

echo.
echo ================================================================
echo  CivicPulse is starting at  http://127.0.0.1:8000
echo  Your browser will open in a few seconds.
echo  Keep this window open. Press Ctrl+C to stop the server.
echo ================================================================
echo.

start "" /b cmd /c "ping -n 6 127.0.0.1 >nul & start http://127.0.0.1:8000"

cd backend
..\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
