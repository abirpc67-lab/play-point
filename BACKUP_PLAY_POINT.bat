@echo off
REM ============================================================
REM  PLAY POINT — BACKUP (Windows)
REM  SQLite: copies data\play_point.db to backups\ with a timestamp.
REM  PostgreSQL: prints the pg_dump command to run instead.
REM ============================================================
chcp 65001 >nul
cd /d %~dp0

for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set TS=%%i
if not exist backups mkdir backups

if exist data\play_point.db (
  copy data\play_point.db backups\play_point-%TS%.db >nul
  echo [OK] SQLite backup saved: backups\play_point-%TS%.db
) else (
  echo [INFO] No SQLite database file found at data\play_point.db
)

echo.
echo For PostgreSQL, run:
echo   pg_dump -U playpoint -d play_point -F c -f backups\play_point-%TS%.dump
echo.
echo Keep backups somewhere safe. They contain user and order data.
pause
