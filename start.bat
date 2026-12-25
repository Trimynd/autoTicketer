@echo off
title autoTicketer Launcher

echo Starting backend API (auto-reload) on http://127.0.0.1:8000 ...
start "autoTicketer Backend" cmd /k "cd /d "%~dp0backend" && python -m api.watch"

if not exist "%~dp0frontend\node_modules" (
    echo Installing frontend dependencies...
    cd /d "%~dp0frontend" && call npm install
)

echo Starting frontend on http://localhost:5173 ...
start "autoTicketer Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

timeout /t 3 /nobreak >nul
start http://localhost:5173
