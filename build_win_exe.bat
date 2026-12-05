@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [¥ÌŒÛ] Œ¥’“µΩ–Èƒ‚ª∑æ≥ .venv\Scripts\python.exe
    pause
    exit /b 1
)

".venv\Scripts\python.exe" "scripts\build_win_exe.py"
pause
