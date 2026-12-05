"""使用 PyInstaller 将 spss-agent 打包为 Windows 独立免环境桌面应用。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ICON_PATH = PROJECT_ROOT / "desktop-ui" / "src-tauri" / "icons" / "icon.ico"


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("未安装 PyInstaller，请先运行：")
        print('  .\\.venv\\Scripts\\pip install -e ".[packaging]"')
        return 1

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        "spss-agent",
        "--add-data",
        f"{PROJECT_ROOT / 'templates' / 'spss'};templates/spss",
        "--add-data",
        f"{PROJECT_ROOT / 'tests' / 'fixtures'};tests/fixtures",
        "--add-data",
        f"{PROJECT_ROOT / '.env.example'};.",
        "--hidden-import",
        "pyreadstat",
        "--hidden-import",
        "lxml.etree",
        "--hidden-import",
        "matplotlib.backends.backend_svg",
        "--hidden-import",
        "matplotlib.backends.backend_mixed",
    ]
    if ICON_PATH.exists():
        cmd.extend(["--icon", str(ICON_PATH)])
    cmd.append(str(PROJECT_ROOT / "desktop_app.py"))
    print("执行打包命令：", " ".join(cmd))
    return subprocess.call(cmd, cwd=str(PROJECT_ROOT))


if __name__ == "__main__":
    raise SystemExit(main())
