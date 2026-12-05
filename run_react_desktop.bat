@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [错误] 未找到虚拟环境 .venv\Scripts\python.exe
    pause
    exit /b 1
)

if not exist "desktop-ui\dist\index.html" (
    echo [提示] 正在首次构建 TS+React 前端...
    cmd /c "cd /d desktop-ui && npm run build"
)

echo 正在启动 Python FastAPI 数据/AI 引擎 (127.0.0.1:18765)...
start "spss-agent-engine" /B ".venv\Scripts\pythonw.exe" -m src.api.server --host 127.0.0.1 --port 18765
timeout /t 2 /nobreak > nul

set "EDGE1=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
set "EDGE2=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if exist "%EDGE1%" (
    start "" "%EDGE1%" --app=http://127.0.0.1:18765
) else if exist "%EDGE2%" (
    start "" "%EDGE2%" --app=http://127.0.0.1:18765
) else (
    start "" "http://127.0.0.1:18765"
)
echo 已打开 TS+React 桌面窗口！关闭窗口后如需结束后台引擎，可关闭终端或任务管理器。
