"""使用 PyInstaller 将 FastAPI 数据/AI 引擎打包为 Tauri Sidecar 可执行文件。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = PROJECT_ROOT / "desktop-ui" / "src-tauri" / "binaries"
ICON_PATH = PROJECT_ROOT / "desktop-ui" / "src-tauri" / "icons" / "icon.ico"


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("未安装 PyInstaller，请先运行：")
        print('  .\\.venv\\Scripts\\pip install -e ".[packaging]"')
        return 1

    BIN_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--noconsole",
        "--name",
        "spss-agent-engine",
        "--distpath",
        str(BIN_DIR),
        "--add-data",
        f"{PROJECT_ROOT / 'templates' / 'spss'};templates/spss",
        "--add-data",
        f"{PROJECT_ROOT / 'tests' / 'fixtures'};tests/fixtures",
        "--add-data",
        f"{PROJECT_ROOT / '.env.example'};.",
        # 彻底剔除死重与未引用重型依赖（实测砍掉 ~180 MB 体积与 >2,500 无用模块）
        "--exclude-module",
        "pyarrow",
        "--exclude-module",
        "scipy",
        "--exclude-module",
        "openai",
        "--exclude-module",
        "PySide6",
        "--exclude-module",
        "shiboken6",
        "--exclude-module",
        "streamlit",
        "--exclude-module",
        "altair",
        "--exclude-module",
        "pydeck",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "_pytest",
        "--exclude-module",
        "pygments",
        "--exclude-module",
        "setuptools",
        "--exclude-module",
        "pkg_resources",
        "--exclude-module",
        "narwhals",
        "--exclude-module",
        "websockets",
        "--exclude-module",
        "IPython",
        "--exclude-module",
        "matplotlib.tests",
        "--exclude-module",
        "numpy.tests",
        "--exclude-module",
        "pandas.tests",
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols",
        "--hidden-import",
        "uvicorn.protocols.http",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.lifespan",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "pyreadstat",
        "--hidden-import",
        "openpyxl",
        "--hidden-import",
        "docx",
        "--hidden-import",
        "lxml.etree",
        "--hidden-import",
        "matplotlib.backends.backend_agg",
        "--collect-submodules",
        "pyreadstat",
        "--collect-submodules",
        "src.core",
        "--collect-submodules",
        "src.exporters",
        "--collect-submodules",
        "src.llm",
    ]
    if ICON_PATH.exists():
        cmd.extend(["--icon", str(ICON_PATH)])
    cmd.append(str(PROJECT_ROOT / "src" / "api" / "server.py"))
    print("执行 Sidecar 打包：", " ".join(cmd))
    return subprocess.call(cmd, cwd=str(PROJECT_ROOT))


if __name__ == "__main__":
    raise SystemExit(main())
