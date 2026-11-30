@echo off
REM ============================================================
REM  PLAY POINT — START (Windows)
REM  Starts the Telegram bot + web admin dashboard on localhost.
REM  Dashboard: http://127.0.0.1:8000
REM  The bot needs a BOT_TOKEN in .env (from @BotFather).
REM ============================================================
chcp 65001 >nul
title PLAY POINT
cd /d %~dp0

echo ========================================
echo   PLAY POINT - Starting...
echo ========================================

python --version >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python 3.12+ is not installed or not on PATH.
  echo         Install Python from https://www.python.org/downloads/
  echo         and tick "Add python.exe to PATH" during setup.
  pause
  exit /b 1
)

if not exist .venv\Scripts\python.exe (
  echo [1/4] Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Could not create the virtual environment.
    pause
    exit /b 1
  )
)
call .venv\Scripts\activate.bat

python -c "import aiogram" >nul 2>&1
if errorlevel 1 (
  echo [2/4] Installing dependencies (free, from PyPI)...
  pip install -r requirements.txt
  if errorlevel 1 (
    echo [ERROR] Dependency install failed. Check your internet connection.
    pause
    exit /b 1
  )
) else (
  echo [2/4] Dependencies already installed.
)

if not exist .env (
  echo [3/4] Creating .env from .env.example ...
  copy .env.example .env >nul
  echo.
  echo [ACTION NEEDED] Open .env and paste your BOT_TOKEN from @BotFather,
  echo then run START_PLAY_POINT.bat again. The bot cannot start without it.
  echo.
  pause
  exit /b 0
)

echo [3/4] Initialising database...
python scripts\init_db.py
if errorlevel 1 (
  echo [ERROR] Database initialisation failed.
  pause
  exit /b 1
)

echo [4/4] Starting bot + dashboard...
echo.
echo   Dashboard: http://127.0.0.1:8000
echo   Bot:       @playpointbd_official_bot
echo   Logs:      logs\play_point.log
echo.
echo   Keep this window open. The bot stops when you close it.
echo   Production is INACTIVE by design (test mode only).
echo.
python main.py
echo.
echo PLAY POINT stopped.
pause
