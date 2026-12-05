"""基于 QThread 的通用异步后台任务执行器（防止阻塞 UI 主线程）。"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QThread, Signal


class AsyncTaskWorker(QThread):
    """在后台线程执行耗时计算/SPSS/LLM 任务并通过信号回传结果。"""

    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            result = self._fn(*self._args, **self._kwargs)
            self.finished_ok.emit(result)
        except Exception as exc:  # pragma: no cover - 异常分支通过信号返回主线程
            self.failed.emit(str(exc))
