"""桌面端集中会话状态容器与变更信号。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd
from PySide6.QtCore import QObject, Signal

from src.config import AppConfig, load_config
from src.core.data_loader import LoadedDataset
from src.core.spss_runner import SPSSRunResult
from src.llm.prompts import DualPerspectiveInterpretation
from src.schemas.analysis import AnalysisPipelineConfig
from src.schemas.cleaning import (
    CleaningRuleConfig,
    CleaningSummary,
    DiagnosticsReport,
    ScaleDimensionConfig,
)
from src.schemas.results import ParsedAnalysisBundle


class AppSessionState(QObject):
    """全局会话状态对象，连接 5 步向导页面与设置弹窗。"""

    state_changed = Signal(str)

    def __init__(self, config: Optional[AppConfig] = None) -> None:
        super().__init__()
        self.config: AppConfig = config or load_config()
        self.dataset: Optional[LoadedDataset] = None
        self.dimensions: list[ScaleDimensionConfig] = []
        self.cleaning_rules: Optional[CleaningRuleConfig] = None
        self.cleaned_df: Optional[pd.DataFrame] = None
        self.cleaning_summary: Optional[CleaningSummary] = None
        self.diagnostics: Optional[DiagnosticsReport] = None
        self.pipeline_config: Optional[AnalysisPipelineConfig] = None
        self.generated_syntax: str = ""
        self.spss_run_result: Optional[SPSSRunResult] = None
        self.parsed_bundle: Optional[ParsedAnalysisBundle] = None
        self.interpretation: Optional[DualPerspectiveInterpretation] = None
        self.last_export_dir: Optional[Path] = None

    def notify(self, topic: str) -> None:
        self.state_changed.emit(topic)

    def reset_downstream(self, from_step: int) -> None:
        """当用户修改前置步骤时清理过期下游状态。"""
        if from_step <= 1:
            self.cleaning_rules = None
            self.cleaned_df = None
            self.cleaning_summary = None
            self.diagnostics = None
        if from_step <= 2:
            self.pipeline_config = None
            self.generated_syntax = ""
        if from_step <= 3:
            self.spss_run_result = None
            self.parsed_bundle = None
            self.interpretation = None
            self.last_export_dir = None
