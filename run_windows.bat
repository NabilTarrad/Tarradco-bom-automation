@echo off
chcp 65001 >nul
title TARRADCO BOM
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Install Python 3.11+ from python.org and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo First run: creating the environment and installing packages ...
  python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 ( echo Install failed - check the internet connection and run again. & pause & exit /b 1 )
)
".venv\Scripts\python.exe" -m pip install -q unrar-cffi py7zr >nul 2>nul
echo.
echo  TARRADCO BOM is running. Leave this window open.
echo  On this PC open:      http://localhost:8000
echo  From other office PCs use the address printed below.
echo.
start "" http://localhost:8000
".venv\Scripts\python.exe" webapp\app.py
pause
