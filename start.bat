@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3.11+ is required. & exit /b 1)
where node >nul 2>nul || (echo Node.js 20+ is required. & exit /b 1)
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -e ".[dev]" || exit /b 1
if not exist frontend\node_modules call npm --prefix frontend install || exit /b 1
call npm --prefix frontend run build || exit /b 1
start "" "http://127.0.0.1:8000"
python -m uvicorn backend.skazogran.main:app --host 127.0.0.1 --port 8000

