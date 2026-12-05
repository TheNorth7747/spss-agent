@echo off
cd /d "%~dp0"

where cargo > nul 2>&1
if errorlevel 1 (
    echo [提示] 本机尚未安装 Rust (cargo) 工具链，无法编译 Tauri 桌面壳。
    echo.
    echo 请先安装以下两项环境后再运行本脚本：
    echo   1. Rust 工具链：winget install Rustlang.Rustup
    echo   2. MSVC C++ 生成工具：Visual Studio Build Tools (勾选 C++ 桌面开发)
    echo.
    echo 如需立即免 Rust 体验新版 TS+React 桌面端，请双击：run_react_desktop.bat
    pause
    exit /b 1
)

cd /d "%~dp0desktop-ui"
npx @tauri-apps/cli dev
pause
