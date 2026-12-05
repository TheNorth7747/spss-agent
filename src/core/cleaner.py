"""确定性问卷清洗引擎：废卷筛查、缺失值填补、反向计分与量表维度合成。"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.schemas.cleaning import CleaningRuleConfig, CleaningSummary


def _longest_consecutive_same(values: list[Any]) -> int:
    """计算非缺失值序列中的最长连续相同值长度。"""
    valid = [v for v in values if not pd.isna(v)]
    if not valid:
        return 0
    best = 1
    current = 1
    for i in range(1, len(valid)):
        if valid[i] == valid[i - 1]:
            current += 1
            if current > best:
                best = current
        else:
            current = 1
    return best


def _values_equal(actual: Any, expected: Any) -> bool:
    """稳健比较测谎题实际作答与预期答案（兼容 int/float/str 数值表达）。"""
    if pd.isna(actual):
        return False
    if actual == expected:
        return True
    try:
        return float(str(actual).strip()) == float(str(expected).strip())
    except (TypeError, ValueError):
        return str(actual).strip() == str(expected).strip()


def _resolve_scale_columns(df: pd.DataFrame, rules: CleaningRuleConfig) -> list[str]:
    """解析用于直线作答与零方差检测的题项列。"""
    if rules.straight_lining_columns:
        return [c for c in rules.straight_lining_columns if c in df.columns]

    dim_items: list[str] = []
    for dim in rules.dimensions:
        for item in dim.items:
            if item in df.columns and item not in dim_items:
                dim_items.append(item)
    if dim_items:
        return dim_items

    excluded = set()
    if rules.duration_column:
        excluded.add(rules.duration_column)
    for chk in rules.attention_checks:
        excluded.add(chk.column)

    return [
        c
        for c in df.columns
        if c not in excluded and pd.api.types.is_numeric_dtype(df[c])
    ]


def clean_survey_data(
    df: pd.DataFrame,
    rules: CleaningRuleConfig,
) -> tuple[pd.DataFrame, CleaningSummary]:
    """执行废卷筛查、缺失填补、反向计分及维度合成，返回清洗后的 DataFrame 与详细摘要。"""
    work_df = df.copy()
    total_rows = len(work_df)

    scale_cols = _resolve_scale_columns(work_df, rules)
    missing_check_cols = scale_cols if scale_cols else list(work_df.columns)

    reason_counts: dict[str, int] = {
        "short_duration": 0,
        "straight_lining": 0,
        "zero_variance": 0,
        "attention_check": 0,
        "high_missing": 0,
    }
    removed_reasons_per_row: dict[int, list[str]] = {}
    keep_mask = np.ones(total_rows, dtype=bool)

    effective_min_duration: float | None = None
    if rules.duration_column and rules.duration_column in work_df.columns:
        if rules.min_duration_seconds is not None:
            effective_min_duration = float(rules.min_duration_seconds)
        if rules.min_duration_median_ratio is not None:
            dur_series = pd.to_numeric(work_df[rules.duration_column], errors="coerce").dropna()
            if not dur_series.empty:
                median_threshold = float(dur_series.median()) * float(rules.min_duration_median_ratio)
                effective_min_duration = (
                    max(effective_min_duration, median_threshold)
                    if effective_min_duration is not None
                    else median_threshold
                )

    for pos, (orig_idx, row) in enumerate(work_df.iterrows()):
        reasons: list[str] = []

        # 1. 作答时长过短检测（支持固定秒数阈值与中位数比例阈值）
        if (
            rules.duration_column
            and effective_min_duration is not None
            and rules.duration_column in work_df.columns
        ):
            dur = pd.to_numeric(row[rules.duration_column], errors="coerce")
            if pd.isna(dur) or float(dur) < effective_min_duration:
                reasons.append("short_duration")

        # 2. 注意力检测题（测谎题）校验
        if rules.attention_checks:
            failed_attention = False
            for chk in rules.attention_checks:
                if chk.column in work_df.columns:
                    if not _values_equal(row[chk.column], chk.expected_value):
                        failed_attention = True
                        break
            if failed_attention:
                reasons.append("attention_check")

        # 3. 直线作答与零方差检测
        if scale_cols:
            scale_vals = [row[c] for c in scale_cols]
            if rules.max_consecutive_same is not None:
                run_len = _longest_consecutive_same(scale_vals)
                if run_len >= rules.max_consecutive_same:
                    reasons.append("straight_lining")

            if rules.drop_zero_variance:
                numeric_vals = pd.to_numeric(
                    pd.Series(scale_vals, dtype="object"), errors="coerce"
                ).dropna()
                if len(numeric_vals) >= 2 and float(numeric_vals.std(ddof=0)) == 0.0:
                    reasons.append("zero_variance")

        # 4. 行缺失值比例检测
        if rules.max_missing_ratio is not None and missing_check_cols:
            n_missing = sum(pd.isna(row[c]) for c in missing_check_cols)
            missing_ratio = n_missing / len(missing_check_cols)
            if missing_ratio > rules.max_missing_ratio:
                reasons.append("high_missing")

        if reasons:
            keep_mask[pos] = False
            row_key = int(orig_idx) if isinstance(orig_idx, (int, np.integer)) else pos
            removed_reasons_per_row[row_key] = reasons
            for r in reasons:
                reason_counts[r] = reason_counts.get(r, 0) + 1

    cleaned_df = work_df.loc[keep_mask].copy().reset_index(drop=True)

    # 5. 对保留样本执行可选缺失值填补
    if rules.missing_imputation != "none" and not cleaned_df.empty:
        impute_cols = scale_cols if scale_cols else [
            c for c in cleaned_df.columns if pd.api.types.is_numeric_dtype(cleaned_df[c])
        ]
        for col in impute_cols:
            if not cleaned_df[col].isna().any():
                continue
            numeric_col = pd.to_numeric(cleaned_df[col], errors="coerce")
            if numeric_col.dropna().empty:
                continue
            if rules.missing_imputation == "mean":
                fill_val = float(numeric_col.mean())
            elif rules.missing_imputation == "median":
                fill_val = float(numeric_col.median())
            elif rules.missing_imputation == "mode":
                modes = numeric_col.mode(dropna=True)
                fill_val = float(modes.iloc[0]) if not modes.empty else float(numeric_col.mean())
            else:
                continue
            cleaned_df[col] = numeric_col.fillna(fill_val)

    # 6. 反向计分与维度合成（确保每个反向题仅反向一次）
    reversed_items_done: list[str] = []
    reversed_seen: set[str] = set()
    computed_dimensions: list[str] = []

    for dim in rules.dimensions:
        for item in dim.reverse_items:
            if item in cleaned_df.columns and item not in reversed_seen:
                numeric_series = pd.to_numeric(cleaned_df[item], errors="coerce")
                cleaned_df[item] = dim.max_val + dim.min_val - numeric_series
                reversed_seen.add(item)
                reversed_items_done.append(item)

        present_items = [it for it in dim.items if it in cleaned_df.columns]
        if present_items:
            item_frame = cleaned_df[present_items].apply(pd.to_numeric, errors="coerce")
            if dim.aggregation == "mean":
                cleaned_df[dim.name] = item_frame.mean(axis=1)
            else:
                cleaned_df[dim.name] = item_frame.sum(axis=1, min_count=1)
            computed_dimensions.append(dim.name)

    removed_indices = sorted(removed_reasons_per_row.keys())
    summary = CleaningSummary(
        total_rows=total_rows,
        valid_rows=len(cleaned_df),
        removed_total=total_rows - len(cleaned_df),
        removed_by_reason=reason_counts,
        removed_row_indices=removed_indices,
        removed_reasons_per_row=removed_reasons_per_row,
        reversed_items=reversed_items_done,
        computed_dimensions=computed_dimensions,
    )
    return cleaned_df, summary
