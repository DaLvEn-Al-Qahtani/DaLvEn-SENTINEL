@echo off
setlocal
cd /d "%~dp0"
title DaLvEn SENTINEL - development mode

if not exist ".venv\Scripts\python.exe" (
  echo [SENTINEL] Run setup.bat first.
  pause
  exit /b 1
)

echo Starting backend API on http://127.0.0.1:8000 (no browser)...
start "SENTINEL backend" cmd /k ".venv\Scripts\python.exe backend\run.py --reload --no-browser --port 8000"

echo Starting Vite dev server on http://localhost:5173 ...
start "SENTINEL frontend" cmd /k "cd frontend && npm.cmd run dev"

echo.
echo Open http://localhost:5173 in your browser (API calls are proxied to port 8000).
echo Close the two opened windows to stop the development servers.
timeout /t 4 >nul
start "" "http://localhost:5173/"
endlocal
