"""线程安全的本地单会话状态管理器（含演示模式隔离、回改过期追踪与表单持久化）。"""

from __future__ import annotations

import math
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from src.config import AppConfig, load_config
from src.schemas.analysis import AnalysisPipelineConfig
from src.schemas.charts import ChartSpec
from src.schemas.cleaning import (
    CleaningRuleConfig,
    CleaningSummary,
    DiagnosticsReport,
    ScaleDimensionConfig,
)
from src.schemas.results import ParsedAnalysisBundle

if TYPE_CHECKING:
    import pandas as pd
    from src.core.data_loader import LoadedDataset
    from src.core.spss_runner import SPSSRunResult
    from src.llm.prompts import DualPerspectiveInterpretation


def _is_na(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    try:
        # 兼容 pandas.NA / numpy.nan / NaT 而无需在模块顶层导入 pandas
        return bool(val != val)
    except Exception:
        return False


def df_preview_records(df: "pd.DataFrame", limit: int = 10) -> dict[str, Any]:
    """将 DataFrame 前 N 行安全序列化为 JSON 友好格式（NaN -> None）。"""
    head = df.head(limit)
    cols = [str(c) for c in head.columns]
    rows: list[dict[str, Any]] = []
    for tup in head.itertuples(index=False, name=None):
        rec: dict[str, Any] = {}
        for col, val in zip(cols, tup):
            if _is_na(val):
                rec[col] = None
            elif hasattr(val, "item"):
                rec[col] = val.item()
            else:
                rec[col] = val
        rows.append(rec)
    return {
        "columns": [str(c) for c in df.columns],
        "rows": rows,
        "total_rows": int(len(df)),
        "total_cols": int(len(df.columns)),
    }


def _extract_column_unique_values(df: pd.DataFrame, max_unique: int = 12) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {}
    for col in df.columns:
        non_null = df[col].dropna()
        if non_null.empty:
            continue
        uniq = non_null.unique()
        if len(uniq) <= max_unique:
            vals = []
            for v in uniq:
                vals.append(v.item() if hasattr(v, "item") else v)
            try:
                vals = sorted(vals)
            except TypeError:
                pass
            out[str(col)] = vals
    return out


class LocalSessionManager:
    """单用户本地工作台会话状态容器。"""

    def __init__(self, config: Optional[AppConfig] = None) -> None:
        self._lock = threading.RLock()
        self.config: AppConfig = config or load_config()
        self.is_demo_mode: bool = False
        self.stale_steps: list[int] = []
        self.dataset_name: Optional[str] = None
        self.dataset: Optional[LoadedDataset] = None
        self.dimensions: list[ScaleDimensionConfig] = []
        self.cleaning_rules: Optional[CleaningRuleConfig] = None
        self.cleaned_df: Optional[pd.DataFrame] = None
        self.cleaning_summary: Optional[CleaningSummary] = None
        self.diagnostics: Optional[DiagnosticsReport] = None
        self.pipeline_config: Optional[AnalysisPipelineConfig] = None
        self.generated_syntax: str = ""
        self.oms_balanced: bool = False
        self.spss_run_result: Optional["SPSSRunResult"] = None
        self.engine_mode: Optional[str] = None
        self.compute_elapsed_ms: Optional[float] = None
        self.parsed_bundle: Optional[ParsedAnalysisBundle] = None
        self.interpretation: Optional["DualPerspectiveInterpretation"] = None
        self.interpretation_unmatched: list[str] = []
        self.last_export_dir: Optional[Path] = None
        self.export_artifacts: dict[str, Path] = {}
        self.preview_plots: dict[int, Path] = {}
        self.charts: list[ChartSpec] = []
        self.chart_files: dict[str, Path] = {}
        self.chart_render_keys: dict[str, str] = {}
        self._unique_vals_cache_id: Optional[int] = None
        self._unique_vals_cache: dict[str, list[Any]] = {}
        self._preview_cache_id: Optional[int] = None
        self._preview_cache: Optional[dict[str, Any]] = None

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def mark_step_fresh(self, step: int) -> None:
        with self._lock:
            self.stale_steps = [s for s in self.stale_steps if s != step]

    def reset_all(self) -> None:
        """彻底重置整个分析会话，回到初始未导入状态。"""
        with self._lock:
            self.is_demo_mode = False
            self.stale_steps = []
            self.dataset_name = None
            self.dataset = None
            self.dimensions = []
            self.cleaning_rules = None
            self.cleaned_df = None
            self.cleaning_summary = None
            self.diagnostics = None
            self.pipeline_config = None
            self.generated_syntax = ""
            self.oms_balanced = False
            self.spss_run_result = None
            self.engine_mode = None
            self.compute_elapsed_ms = None
            self.parsed_bundle = None
            self.interpretation = None
            self.interpretation_unmatched = []
            self.last_export_dir = None
            self.export_artifacts = {}
            self.preview_plots = {}
            self.charts = []
            self.chart_files = {}
            self.chart_render_keys = {}
            self._unique_vals_cache_id = None
            self._unique_vals_cache = {}
            self._preview_cache_id = None
            self._preview_cache = None

    def reset_downstream(self, from_step: int, track_stale: bool = True) -> None:
        """修改前置步骤时清理过期下游状态，并精确记录曾已完成但现已过期的步骤号。"""
        with self._lock:
            had_step = {
                2: self.cleaning_summary is not None,
                3: self.oms_balanced or self.pipeline_config is not None,
                4: self.parsed_bundle is not None or self.spss_run_result is not None,
                5: self.last_export_dir is not None or self.interpretation is not None,
            }
            new_stale = set(self.stale_steps)

            if from_step <= 1:
                if track_stale and had_step[2]:
                    new_stale.add(2)
                self.cleaning_rules = None
                self.cleaned_df = None
                self.cleaning_summary = None
                self.diagnostics = None
            if from_step <= 2:
                if track_stale and had_step[3]:
                    new_stale.add(3)
                self.pipeline_config = None
                self.generated_syntax = ""
                self.oms_balanced = False
            if from_step <= 3:
                if track_stale and had_step[4]:
                    new_stale.add(4)
                if track_stale and had_step[5]:
                    new_stale.add(5)
                self.spss_run_result = None
                self.engine_mode = None
                self.compute_elapsed_ms = None
                self.parsed_bundle = None
                self.interpretation = None
                self.interpretation_unmatched = []
                self.last_export_dir = None
                self.export_artifacts = {}
                self.preview_plots = {}
                self.charts = []
                self.chart_files = {}
                self.chart_render_keys = {}

            self.stale_steps = sorted(s for s in new_stale if s > from_step)

    def available_columns(self) -> list[str]:
        if self.cleaned_df is not None:
            return [str(c) for c in self.cleaned_df.columns]
        if self.dataset is not None:
            cols = [str(c) for c in self.dataset.df.columns]
            for d in self.dimensions:
                if d.name not in cols:
                    cols.append(d.name)
            return cols
        return []

    def to_summary_dict(self) -> dict[str, Any]:
        with self._lock:
            ds_info = None
            if self.dataset is not None:
                active_df = self.cleaned_df if self.cleaned_df is not None else self.dataset.df
                active_id = id(active_df)
                if self._unique_vals_cache_id != active_id:
                    self._unique_vals_cache = _extract_column_unique_values(active_df)
                    self._unique_vals_cache_id = active_id
                raw_id = id(self.dataset.df)
                if self._preview_cache_id != raw_id or self._preview_cache is None:
                    self._preview_cache = df_preview_records(self.dataset.df, limit=10)
                    self._preview_cache_id = raw_id
                ds_info = {
                    "file_name": self.dataset_name or "survey",
                    "mappings": [m.model_dump(mode="json") for m in self.dataset.mappings],
                    "variable_labels": self.dataset.variable_labels,
                    "column_unique_values": self._unique_vals_cache,
                    "preview": self._preview_cache,
                }
            return {
                "is_demo_mode": self.is_demo_mode,
                "stale_steps": list(self.stale_steps),
                "dataset": ds_info,
                "dimensions": [d.model_dump(mode="json") for d in self.dimensions],
                "available_columns": self.available_columns(),
                "cleaning_rules": (
                    self.cleaning_rules.model_dump(mode="json")
                    if self.cleaning_rules
                    else None
                ),
                "cleaning_summary": (
                    self.cleaning_summary.model_dump(mode="json")
                    if self.cleaning_summary
                    else None
                ),
                "diagnostics": (
                    self.diagnostics.model_dump(mode="json")
                    if self.diagnostics
                    else None
                ),
                "pipeline_config": (
                    self.pipeline_config.model_dump(mode="json")
                    if self.pipeline_config
                    else None
                ),
                "generated_syntax": self.generated_syntax,
                "oms_balanced": self.oms_balanced,
                "spss_run_result": (
                    self.spss_run_result.model_dump(mode="json")
                    if self.spss_run_result
                    else None
                ),
                "engine_mode": self.engine_mode,
                "compute_elapsed_ms": self.compute_elapsed_ms,
                "parsed_bundle": (
                    self.parsed_bundle.model_dump(mode="json")
                    if self.parsed_bundle
                    else None
                ),
                "interpretation": (
                    self.interpretation.model_dump(mode="json")
                    if self.interpretation
                    else None
                ),
                "interpretation_unmatched": self.interpretation_unmatched,
                "last_export_dir": str(self.last_export_dir) if self.last_export_dir else None,
                "export_artifacts": {k: str(v) for k, v in self.export_artifacts.items()},
                "charts": [c.model_dump(mode="json") for c in self.charts],
            }
