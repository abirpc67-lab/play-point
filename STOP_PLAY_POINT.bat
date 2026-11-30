@echo off
REM ============================================================
REM  PLAY POINT — STOP (Windows)
REM  Stops the bot started by START_PLAY_POINT.bat (via PID file).
REM ============================================================
chcp 65001 >nul
cd /d %~dp0

if exist logs\play_point.pid (
  set /p PID=<logs\play_point.pid
  echo Stopping PLAY POINT (PID %PID%)...
  taskkill /PID %PID% /F >nul 2>&1
  if errorlevel 1 (
    echo [INFO] Process %PID% was not running anymore.
  ) else (
    echo PLAY POINT stopped.
  )
  del logs\play_point.pid >nul 2>&1
) else (
  echo [INFO] No PID file found (logs\play_point.pid).
  echo        If the bot is running in a window, close that window,
  echo        or stop it with Ctrl+C.
)
pause
