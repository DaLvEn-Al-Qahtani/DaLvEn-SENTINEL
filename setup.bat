@echo off
setlocal
cd /d "%~dp0"
title DaLvEn SENTINEL - setup

echo [1/4] Python virtual environment (.venv)
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 (
    echo [SENTINEL] Could not create the virtual environment. Install Python 3.11+ and make sure "python" is on PATH.
    pause
    exit /b 1
  )
)

echo [2/4] Python dependencies
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r backend\requirements.txt
if errorlevel 1 (
  echo [SENTINEL] Failed to install Python dependencies.
  pause
  exit /b 1
)

echo [3/4] Frontend dependencies
pushd frontend
call npm.cmd install --no-audit --no-fund
if errorlevel 1 (
  echo [SENTINEL] Failed to install frontend dependencies. Node.js 18+ is required.
  popd
  pause
  exit /b 1
)

echo [4/4] Building the frontend bundle (frontend\dist)
call npm.cmd run build
if errorlevel 1 (
  echo [SENTINEL] Frontend build failed.
  popd
  pause
  exit /b 1
)
popd

echo.
echo Setup complete. Double-click start.bat to launch DaLvEn SENTINEL.
pause
endlocal
