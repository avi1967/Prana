@echo off
title Green Wave Launcher
echo Starting GREEN WAVE Backend (port 8001) and Control Room Dashboard (port 5173)...
echo Safety Notice: Running in SIMULATION MODE for hackathon demonstration only.
echo.

start "Green Wave Backend (:8001)" cmd /k "cd /d %~dp0green-wave-backend && python main.py"
timeout /t 2 /nobreak >nul
start "Green Wave Dashboard (:5173)" cmd /k "cd /d %~dp0frontend && npm.cmd run dev"

echo.
echo Both services launched in separate windows:
echo   Backend API : http://127.0.0.1:8001/docs
echo   Dashboard   : http://localhost:5173
echo.
pause
