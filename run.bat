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

echo 正在启动 spss-agent 网页工作台...
".venv\Scripts\python.exe" -m streamlit run app.py
if errorlevel 1 (
    echo.
    echo [提示] 启动失败，请检查端口占用或依赖安装情况。
    pause
)
