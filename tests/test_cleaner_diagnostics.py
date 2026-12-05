"""M1 清洗与本地心理测量诊断单元测试（200 份模拟教育心理学问卷）。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.core.cleaner import clean_survey_data
from src.core.data_loader import is_valid_spss_var_name, load_survey_data, save_dataset
from src.core.diagnostics import (
    analyze_dimension_reliability,
    compute_cronbach_alpha,
    compute_kmo_bartlett,
    run_diagnostics,
)
from src.schemas.cleaning import (
    AttentionCheckRule,
    CleaningRuleConfig,
    ScaleDimensionConfig,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
SAMPLE_CSV = FIXTURES_DIR / "sample_edu_psych_survey.csv"


def _manual_cronbach_alpha(df: pd.DataFrame) -> float:
    arr = df.dropna().to_numpy(dtype=float)
    k = arr.shape[1]
    item_vars = arr.var(axis=0, ddof=1).sum()
    total_var = arr.sum(axis=1).var(ddof=1)
    return float((k / (k - 1.0)) * (1.0 - item_vars / total_var))


def test_load_and_sav_roundtrip(tmp_path: Path) -> None:
    ds = load_survey_data(SAMPLE_CSV)
    assert len(ds.df) == 200
    assert all(is_valid_spss_var_name(c) for c in ds.df.columns)
    by_orig = {m.original_name: m for m in ds.mappings}
    # 角色与语义命名校验：元信息/分组/前后测/测谎题不占用 Q1 题号
    assert by_orig["作答时长(秒)"].spss_name == "Duration"
    assert by_orig["作答时长(秒)"].role == "meta"
    assert by_orig["性别"].spss_name == "Gender"
    assert by_orig["性别"].role == "demographic"
    assert by_orig["性别"].measure == "nominal"
    assert by_orig["组别"].spss_name == "Group"
    assert by_orig["组别"].measure == "nominal"
    assert by_orig["前测总分"].spss_name == "PreTest"
    assert by_orig["前测总分"].role == "score"
    assert by_orig["后测总分"].spss_name == "PostTest"
    assert by_orig["1.我对学习有浓厚兴趣"].spss_name == "Q1"
    assert by_orig["1.我对学习有浓厚兴趣"].role == "item"
    assert by_orig["注意力检测题_本题请选3"].role == "attention"
    # 中文李克特列应自动转为数值且生成值标签
    assert any(
        "同意" in str(lbls.values())
        for lbls in ds.value_labels.values()
    )
    sav_path = tmp_path / "roundtrip.sav"
    save_dataset(ds.df, sav_path, ds.variable_labels, ds.value_labels)
    assert sav_path.exists()
    reloaded = load_survey_data(sav_path)
    assert len(reloaded.df) == 200


def test_200_survey_cleaning_100pct_accuracy() -> None:
    ds = load_survey_data(SAMPLE_CSV)
    # 找到映射后的变量名
    col_by_orig = {m.original_name: m.spss_name for m in ds.mappings}
    dur_col = col_by_orig["作答时长(秒)"]
    attn_col = col_by_orig["注意力检测题_本题请选3"]
    mot_items = [
        col_by_orig["1.我对学习有浓厚兴趣"],
        col_by_orig["2.我愿意主动完成学习任务"],
        col_by_orig["3.我经常感到学习毫无意义(反向)"],
        col_by_orig["4.遇到困难我也能坚持学习"],
    ]
    eff_items = [
        col_by_orig["5.我相信自己能学好这门课"],
        col_by_orig["6.我有能力解决学习难题"],
        col_by_orig["7.我能有效管理学习情绪"],
    ]
    mh_items = [
        col_by_orig["8.我感到心情愉悦且有活力"],
        col_by_orig["9.我常常感到焦虑和压抑(反向)"],
        col_by_orig["10.我能积极应对学业压力"],
    ]

    rules = CleaningRuleConfig(
        duration_column=dur_col,
        min_duration_seconds=30.0,
        max_consecutive_same=8,
        drop_zero_variance=True,
        attention_checks=[AttentionCheckRule(column=attn_col, expected_value=3)],
        max_missing_ratio=0.2,
        dimensions=[
            ScaleDimensionConfig(
                name="Motivation",
                label="学习动机",
                items=mot_items,
                reverse_items=[mot_items[2]],
                min_val=1.0,
                max_val=5.0,
                aggregation="mean",
            ),
            ScaleDimensionConfig(
                name="SelfEfficacy",
                label="自我效能感",
                items=eff_items,
                reverse_items=[],
                min_val=1.0,
                max_val=5.0,
                aggregation="mean",
            ),
            ScaleDimensionConfig(
                name="MentalHealth",
                label="心理健康",
                items=mh_items,
                reverse_items=[mh_items[1]],
                min_val=1.0,
                max_val=5.0,
                aggregation="mean",
            ),
        ],
    )

    cleaned_df, summary = clean_survey_data(ds.df, rules)
    # 精准识别全部 12 份注入废卷（索引 0..11），有效样本 188 份
    assert summary.removed_total == 12
    assert summary.valid_rows == 188
    assert summary.removed_row_indices == list(range(12))
    assert summary.removed_by_reason["short_duration"] == 3
    assert summary.removed_by_reason["straight_lining"] == 3
    assert summary.removed_by_reason["zero_variance"] == 3
    assert summary.removed_by_reason["attention_check"] == 3
    assert summary.removed_by_reason["high_missing"] == 3

    # 验证反向计分：原第 12 行（第一个有效样本）反向后 + 原值 == 6
    orig_rev_val = float(ds.df.loc[12, mot_items[2]])
    cleaned_rev_val = float(cleaned_df.loc[0, mot_items[2]])
    assert cleaned_rev_val == pytest.approx(6.0 - orig_rev_val, abs=1e-6)
    assert "Motivation" in cleaned_df.columns
    assert "SelfEfficacy" in cleaned_df.columns
    assert "MentalHealth" in cleaned_df.columns


def test_median_duration_ratio_filter() -> None:
    df = pd.DataFrame(
        {
            "dur": [20.0, 90.0, 100.0, 110.0, 120.0],
            "q1": [3, 4, 2, 5, 3],
            "q2": [4, 3, 5, 2, 4],
        }
    )
    rules = CleaningRuleConfig(
        duration_column="dur",
        min_duration_median_ratio=0.5,  # 中位数 100 * 0.5 = 50
        drop_zero_variance=False,
    )
    cleaned, summary = clean_survey_data(df, rules)
    assert summary.removed_total == 1
    assert summary.removed_row_indices == [0]
    assert len(cleaned) == 4


def test_cronbach_alpha_kmo_and_delete_suggestion() -> None:
    ds = load_survey_data(SAMPLE_CSV)
    col_by_orig = {m.original_name: m.spss_name for m in ds.mappings}
    mot_items = [
        col_by_orig["1.我对学习有浓厚兴趣"],
        col_by_orig["2.我愿意主动完成学习任务"],
        col_by_orig["3.我经常感到学习毫无意义(反向)"],
        col_by_orig["4.遇到困难我也能坚持学习"],
    ]
    dim = ScaleDimensionConfig(
        name="Motivation",
        label="学习动机",
        items=mot_items,
        reverse_items=[mot_items[2]],
    )
    rules = CleaningRuleConfig(
        duration_column=col_by_orig["作答时长(秒)"],
        min_duration_seconds=30.0,
        attention_checks=[AttentionCheckRule(column=col_by_orig["注意力检测题_本题请选3"], expected_value=3)],
        max_missing_ratio=0.2,
        dimensions=[dim],
    )
    cleaned_df, _ = clean_survey_data(ds.df, rules)

    alpha = compute_cronbach_alpha(cleaned_df[mot_items])
    expected_alpha = _manual_cronbach_alpha(cleaned_df[mot_items])
    assert abs(alpha - expected_alpha) < 1e-4

    diag = run_diagnostics(cleaned_df, [dim])
    assert abs(diag.reliability[0].cronbach_alpha - expected_alpha) < 1e-4
    assert diag.validity is not None
    assert 0.0 <= diag.validity.kmo <= 1.0
    assert diag.validity.bartlett_p < 0.05
    assert len(diag.distributions) == 1
    assert diag.distributions[0].outlier_count_iqr >= 0

    # 注入噪声坏题项，验证删题后 α 提升建议触发
    rng = np.random.default_rng(7)
    noisy_df = cleaned_df[mot_items].copy()
    noisy_df["BadItem"] = rng.integers(1, 6, size=len(noisy_df))
    bad_dim = ScaleDimensionConfig(
        name="MotWithBad",
        items=mot_items + ["BadItem"],
    )
    rel_report = analyze_dimension_reliability(noisy_df, bad_dim)
    bad_stat = next(it for it in rel_report.items if it.item == "BadItem")
    assert bad_stat.suggest_delete is True
    assert bad_stat.alpha_if_deleted > rel_report.cronbach_alpha
