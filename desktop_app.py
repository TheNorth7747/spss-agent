"""spss-agent Windows 原生桌面客户端启动入口（含异常日志与弹窗兜底）。"""

from __future__ import annotations

import ctypes
import sys
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _show_fatal_error(exc: BaseException) -> None:
    log_dir = PROJECT_ROOT / "workspace"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "desktop_error.log"
    tb = traceback.format_exc()
    log_file.write_text(tb, encoding="utf-8")
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"spss-agent 启动或运行异常：\n{exc}\n\n详细日志已保存至：\n{log_file}",
                "spss-agent 错误提示",
                0x10,
            )
        except Exception:
            pass


if __name__ == "__main__":
    try:
        from src.desktop.main_window import launch_desktop_app

        raise SystemExit(launch_desktop_app(sys.argv))
    except SystemExit:
        raise
    except Exception as err:
        _show_fatal_error(err)
        raise SystemExit(1)
