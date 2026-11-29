@echo off
chcp 65001 >nul
title Mirsad - مرصاد
cd /d "%~dp0"
set NEED=0
where python >nul 2>nul || (echo [1/2] تثبيت Python ... & winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements & set NEED=1)
where ffmpeg >nul 2>nul || (echo [2/2] تثبيت ffmpeg ... & winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements & set NEED=1)
if "%NEED%"=="1" (
  echo.
  echo تم التثبيت. سكّر هذه النافذة وافتح الملف مرة ثانية.
  pause
  exit /b
)
if exist cameras.json (set PAGE=app) else (set PAGE=setup)
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8765/%PAGE%"
echo مرصاد يعمل. لا تسكّر هذه النافذة.
python mirsad_bridge.py
pause
