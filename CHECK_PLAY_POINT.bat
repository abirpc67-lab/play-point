@echo off
REM ============================================================
REM  PLAY POINT — HEALTH CHECK (Windows)
REM  Reports whether Python, dependencies, .env, database and the
REM  admin dashboard are working. Does not start or stop anything.
REM ============================================================
chcp 65001 >nul
cd /d %~dp0

echo ========================================
echo   PLAY POINT - Health Check
echo ========================================
echo.

python --version 2>nul
if errorlevel 1 (
  echo [FAIL] Python is not installed or not on PATH.
) else (
  echo [OK]   Python found.
)

if exist .venv\Scripts\python.exe (
  echo [OK]   Virtual environment exists.
  call .venv\Scripts\activate.bat
  python -c "import aiogram, sqlalchemy, fastapi, fpdf; print('[OK]   Dependencies imported.')" 2>nul
  if errorlevel 1 echo [FAIL] Dependencies missing - run START_PLAY_POINT.bat once.
) else (
  echo [FAIL] Virtual environment missing - run START_PLAY_POINT.bat once.
)

if exist .env (
  echo [OK]   .env file exists.
  findstr /C:"PASTE_YOUR_BOT_TOKEN_HERE" .env >nul 2>&1
  if errorlevel 1 (
    echo [OK]   BOT_TOKEN looks set (value is never printed).
  ) else (
    echo [WARN] BOT_TOKEN is still the placeholder - paste your token from @BotFather.
  )
) else (
  echo [FAIL] .env file missing - copy .env.example to .env first.
)

if exist data\play_point.db (
  echo [OK]   SQLite database file exists.
) else (
  echo [INFO] No SQLite database file yet (created on first start).
  echo        For PostgreSQL, check the service separately.
)

curl -s -o nul -w "Dashboard: %%{http_code}\n" http://127.0.0.1:8000/health 2>nul
if errorlevel 1 (
  echo [INFO] Dashboard is not responding (is the bot running?).
)

echo.
echo Done.
pause
