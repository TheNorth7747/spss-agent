"""spss-agent Windows 原生桌面客户端（PySide6，按需延迟导入以避免 API 引擎加载 Qt）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.desktop.main_window import MainWindow, launch_desktop_app

__all__ = ["MainWindow", "launch_desktop_app"]


def __getattr__(name: str) -> Any:
    if name in {"MainWindow", "launch_desktop_app"}:
        from src.desktop import main_window

        return getattr(main_window, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
