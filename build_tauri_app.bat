@echo off
cd /d "%~dp0"

where cargo > nul 2>&1
if errorlevel 1 (
    echo [提示] 本机尚未安装 Rust (cargo)，请先执行：winget install Rustlang.Rustup
    pause
    exit /b 1
)

echo [1/3] 打包 Python 数据/AI Sidecar 引擎...
".venv\Scripts\python.exe" "scripts\build_python_sidecar.py"
if errorlevel 1 (
    pause
    exit /b 1
)

echo [2/3] 构建 TS+React 前端...
cmd /c "cd /d desktop-ui && npm run build"
if errorlevel 1 (
    pause
    exit /b 1
)

echo [3/3] 使用 Tauri v2 打包 Windows 安装包 (.exe / .msi)...
cd /d "%~dp0desktop-ui"
npx @tauri-apps/cli build
pause
