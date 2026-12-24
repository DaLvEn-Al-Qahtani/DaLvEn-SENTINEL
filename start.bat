@echo off
setlocal
cd /d "%~dp0"
title DaLvEn SENTINEL

if not exist ".venv\Scripts\python.exe" (
  echo [SENTINEL] Python environment not found. Run setup.bat once to install it.
  pause
  exit /b 1
)

if not exist "frontend\dist\index.html" (
  echo [SENTINEL] Frontend bundle not found. Run setup.bat once to build it.
  pause
  exit /b 1
)

echo ============================================================
echo   DaLvEn SENTINEL - local server
echo   URL  : http://127.0.0.1:8000
echo   Data : %~dp0data
echo   Stop : press Ctrl+C in this window
echo ============================================================
echo.

".venv\Scripts\python.exe" backend\run.py %*
if errorlevel 1 (
  echo.
  echo [SENTINEL] The server stopped with an error. See the message above.
  pause
)
endlocal
