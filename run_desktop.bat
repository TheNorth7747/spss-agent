@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [错误] 未找到虚拟环境 .venv\Scripts\python.exe
    echo 请先在项目根目录运行：
    echo   python -m venv .venv
    echo   .\.venv\Scripts\pip install -e ".[dev]"
    pause
    exit /b 1
)

echo 正在启动 spss-agent 桌面工作台...
".venv\Scripts\python.exe" "desktop_app.py"
if errorlevel 1 (
    echo.
    echo [提示] 桌面端启动异常，请查看上方错误信息。
    pause
)
