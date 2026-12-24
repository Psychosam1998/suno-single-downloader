@echo off
setlocal
title SoundDrop - Suno Web App
cd /d "%~dp0.."

echo ==========================================
echo          SOUND DROP - SUNO WEB
echo          NO SUNO LOGIN OR TOKEN
echo ==========================================
echo.

where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -c "import requests, rich, cryptography" >nul 2>nul
  if errorlevel 1 (
    py -3 -m pip install --user -r "%~dp0..\requirements.txt"
    if errorlevel 1 goto failed
  )
  start "" http://127.0.0.1:8765
  py -3 "%~dp0app.py"
  echo.
  pause
  exit /b
)

where python >nul 2>nul
if %errorlevel%==0 (
  python -c "import requests, rich, cryptography" >nul 2>nul
  if errorlevel 1 (
    python -m pip install --user -r "%~dp0..\requirements.txt"
    if errorlevel 1 goto failed
  )
  start "" http://127.0.0.1:8765
  python "%~dp0app.py"
  echo.
  pause
  exit /b
)

echo Python 3 was not found. Install Python 3.9+ from https://www.python.org/downloads/
echo.
pause
exit /b 1

:failed
echo Dependency installation failed. Check your internet connection.
echo.
pause
endlocal
