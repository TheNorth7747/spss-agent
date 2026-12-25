"""内置确定性统计引擎单元测试与真实 IBM SPSS 27 / PROCESS v4.1 黄金口径对齐校验。"""

from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.config import load_config
from src.core.cleaner import clean_survey_data
from src.core.data_loader import load_survey_data
from src.core.native_stats import run_native_statistics
from src.core.parsers.oms_xml_parser import parse_oms_xml_file
from src.core.parsers.process_txt_parser import parse_process_txt_file
from src.core.spss_runner import SPSSRunner
from src.core.stat_math import chi2_sf, f_sf, sample_kurtosis, sample_skew, t_sf_two_tailed
from src.schemas.analysis import (
    AnalysisPipelineConfig,
    CorrelationConfig,
    DescriptivesConfig,
    DifferenceConfig,
    MediationConfig,
    RegressionConfig,
)
from src.schemas.cleaning import AttentionCheckRule, CleaningRuleConfig, ScaleDimensionConfig
from src.schemas.results import MediationConclusion

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
SAMPLE_CSV = FIXTURES_DIR / "sample_edu_psych_survey.csv"


def _load_cleaned_sample() -> tuple[pd.DataFrame, dict[str, str], dict[str, dict]]:
    ds = load_survey_data(SAMPLE_CSV)
    by_orig = {m.original_name: m.spss_name for m in ds.mappings}
    dims = [
        ScaleDimensionConfig(
            name="Motivation",
            label="学习动机",
            items=[
                by_orig["1.我对学习有浓厚兴趣"],
                by_orig["2.我愿意主动完成学习任务"],
                by_orig["3.我经常感到学习毫无意义(反向)"],
                by_orig["4.遇到困难我也能坚持学习"],
            ],
            reverse_items=[by_orig["3.我经常感到学习毫无意义(反向)"]],
        ),
        ScaleDimensionConfig(
            name="SelfEfficacy",
            label="自我效能感",
            items=[
                by_orig["5.我相信自己能学好这门课"],
                by_orig["6.我有能力解决学习难题"],
                by_orig["7.我能有效管理学习情绪"],
            ],
        ),
        ScaleDimensionConfig(
            name="MentalHealth",
            label="心理健康",
            items=[
                by_orig["8.我感到心情愉悦且有活力"],
                by_orig["9.我常常感到焦虑和压抑(反向)"],
                by_orig["10.我能积极应对学业压力"],
            ],
            reverse_items=[by_orig["9.我常常感到焦虑和压抑(反向)"]],
        ),
    ]
    rules = CleaningRuleConfig(
        duration_column=by_orig["作答时长(秒)"],
        min_duration_seconds=30.0,
        max_consecutive_same=8,
        drop_zero_variance=True,
        attention_checks=[AttentionCheckRule(column=by_orig["注意力检测题_本题请选3"], expected_value=3)],
        max_missing_ratio=0.2,
        dimensions=dims,
    )
    cdf, _ = clean_survey_data(ds.df, rules)
    val_labels = dict(ds.value_labels)
    val_labels["Gender"] = {1: "男", 2: "女"}
    val_labels["Group"] = {1: "对照班", 2: "实验班"}
    return cdf, ds.variable_labels, val_labels


def test_stat_math_known_quantiles() -> None:
    # 标准统计学教材临界值校验（零 SciPy）
    assert abs(chi2_sf(3.84145882, 1) - 0.05) < 1e-6
    assert abs(chi2_sf(18.30703805, 10) - 0.05) < 1e-6
    assert abs(t_sf_two_tailed(1.95996398, 1e6) - 0.05) < 1e-4
    assert abs(t_sf_two_tailed(2.22813885, 10) - 0.05) < 1e-6
    assert abs(f_sf(3.88529383, 2, 12) - 0.05) < 1e-6
    arr = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    assert abs(sample_skew(arr)) < 1e-12
    assert abs(sample_kurtosis(arr) - (-1.2)) < 1e-12


def test_native_stats_all_5_modules_fast_and_complete() -> None:
    cdf, var_labels, val_labels = _load_cleaned_sample()
    pipeline = AnalysisPipelineConfig(
        descriptives=DescriptivesConfig(
            categorical_vars=["Gender", "Group"],
            continuous_vars=["Motivation", "SelfEfficacy", "MentalHealth", "PreTest", "PostTest"],
        ),
        differences=[
            DifferenceConfig(test_type="independent_t", group_var="Group", group_values=(1, 2), dependent_vars=["PostTest"]),
            DifferenceConfig(test_type="paired_t", paired_vars=[("PreTest", "PostTest")]),
            DifferenceConfig(test_type="oneway_anova", group_var="Group", dependent_vars=["Motivation"]),
            DifferenceConfig(test_type="ancova", group_var="Group", dependent_vars=["PostTest"], covariates=["PreTest"]),
        ],
        correlations=[
            CorrelationConfig(variables=["Motivation", "SelfEfficacy", "MentalHealth"], method="pearson"),
            CorrelationConfig(variables=["Motivation", "SelfEfficacy", "MentalHealth"], method="spearman"),
        ],
        regressions=[
            RegressionConfig(
                dependent_var="MentalHealth",
                blocks=[["Gender", "Group"], ["Motivation", "SelfEfficacy"]],
                include_vif=True,
            )
        ],
        mediations=[
            MediationConfig(
                x="Motivation",
                mediators=["SelfEfficacy"],
                y="MentalHealth",
                bootstrap_samples=5000,
            )
        ],
    )

    t0 = time.perf_counter()
    bundle = run_native_statistics(cdf, pipeline, var_labels=var_labels, value_labels=val_labels)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    # 性能门槛：含 5,000 次 Bootstrap 中介的全 5 模块应在 1 秒内完成（本机实测 ~30-60ms）
    assert elapsed_ms < 1000.0
    assert bundle.descriptives is not None
    assert len(bundle.descriptives.frequencies) == 2
    assert len(bundle.descriptives.descriptives) == 5
    assert len(bundle.differences) == 4
    assert [d.test_type for d in bundle.differences] == [
        "independent_t",
        "paired_t",
        "oneway_anova",
        "ancova",
    ]
    assert len(bundle.correlations) == 2
    assert len(bundle.regressions) == 2
    assert bundle.regressions[1].r_squared >= bundle.regressions[0].r_squared
    assert all(
        (p.vif is None) or (p.vif >= 1.0 - 1e-9)
        for p in bundle.regressions[1].predictors
    )
    assert len(bundle.mediations) == 1
    med = bundle.mediations[0]
    assert med.sample_size == 188
    assert med.bootstrap_samples == 5000
    assert math.isclose(med.indirect_effect, med.a * med.b, rel_tol=1e-9, abs_tol=1e-9)
    assert math.isclose(med.c, med.c_prime + med.indirect_effect, rel_tol=1e-6, abs_tol=1e-6)
    assert med.conclusion in {
        MediationConclusion.PARTIAL_MEDIATION,
        MediationConclusion.FULL_MEDIATION,
        MediationConclusion.NOT_SIGNIFICANT,
        MediationConclusion.SUPPRESSION_EFFECT,
    }


def test_native_stats_parity_golden_spss27() -> None:
    """对照本机真实 IBM SPSS Statistics 27 + Hayes PROCESS v4.1 黄金基准输出逐项核验（<= 1e-4，耗时 ~40ms）。"""
    cdf, var_labels, val_labels = _load_cleaned_sample()
    pipeline = AnalysisPipelineConfig(
        descriptives=DescriptivesConfig(
            categorical_vars=["Gender", "Group"],
            continuous_vars=["Motivation", "SelfEfficacy", "MentalHealth"],
        ),
        differences=[
            DifferenceConfig(test_type="independent_t", group_var="Group", group_values=(1, 2), dependent_vars=["PostTest"]),
            DifferenceConfig(test_type="paired_t", paired_vars=[("PreTest", "PostTest")]),
            DifferenceConfig(test_type="oneway_anova", group_var="Group", dependent_vars=["PostTest"]),
        ],
        correlations=[
            CorrelationConfig(variables=["Motivation", "SelfEfficacy", "MentalHealth"], method="pearson"),
        ],
        regressions=[
            RegressionConfig(
                dependent_var="MentalHealth",
                blocks=[["Gender", "Group"], ["Motivation", "SelfEfficacy"]],
                include_vif=True,
            )
        ],
        mediations=[
            MediationConfig(
                x="Motivation",
                mediators=["SelfEfficacy"],
                y="MentalHealth",
                bootstrap_samples=5000,
            )
        ],
    )

    native = run_native_statistics(cdf, pipeline, var_labels=var_labels, value_labels=val_labels)

    # 1. 差异检验对齐真实 SPSS 27 输出
    ind_t = next(d for d in native.differences if d.test_type == "independent_t")
    assert abs(ind_t.statistic - 3.10166748) < 1e-4
    assert abs(ind_t.p_value - 0.00222410) < 1e-4

    pair_t = next(d for d in native.differences if d.test_type == "paired_t")
    assert abs(pair_t.statistic - (-9.70450977)) < 1e-4
    assert pair_t.p_value < 1e-15

    # 2. Pearson 相关矩阵对齐真实 SPSS 27 输出
    cm = native.correlations[0]
    assert abs(cm.matrix["Motivation"]["SelfEfficacy"] - 0.42732849) < 1e-5
    assert abs(cm.matrix["Motivation"]["MentalHealth"] - 0.61161729) < 1e-5
    assert abs(cm.matrix["SelfEfficacy"]["MentalHealth"] - 0.61671185) < 1e-5

    # 3. 分层多元回归 R²、F、B、t、VIF 对齐真实 SPSS 27 输出
    m1, m2 = native.regressions[0], native.regressions[1]
    assert abs(m1.r_squared - 0.03002951) < 1e-5
    assert abs((m1.f_value or 0.0) - 2.86372570) < 1e-4
    assert abs(m2.r_squared - 0.53833702) < 1e-5
    assert abs((m2.f_value or 0.0) - 53.34826322) < 1e-4

    m2_preds = {p.predictor: p for p in m2.predictors}
    assert abs(m2_preds["Motivation"].b - 0.44003258) < 1e-5
    assert abs(m2_preds["Motivation"].t - 7.31167467) < 1e-4
    assert abs((m2_preds["Motivation"].vif or 0.0) - 1.24876936) < 1e-4
    assert abs(m2_preds["SelfEfficacy"].b - 0.50378339) < 1e-5
    assert abs(m2_preds["SelfEfficacy"].t - 7.86655335) < 1e-4
    assert abs((m2_preds["SelfEfficacy"].vif or 0.0) - 1.22972804) < 1e-4

    # 4. 中介效应 Model 4 对齐真实 Hayes PROCESS v4.1 输出
    nm = native.mediations[0]
    assert abs(nm.a - 0.39850511) < 1e-4
    assert abs(nm.b - 0.49985618) < 1e-4
    assert abs(nm.c - 0.65579731) < 1e-4
    assert abs(nm.c_prime - 0.45660206) < 1e-4
    assert abs(nm.indirect_effect - 0.19919524) < 1e-4
    assert nm.conclusion == MediationConclusion.PARTIAL_MEDIATION
    assert nm.boot_llci > 0.10 and nm.boot_ulci < 0.30


def test_native_stats_parity_live_spss27(tmp_path: Path) -> None:
    """按需开启 RUN_LIVE_SPSS_PARITY=1 时，实时启动本机 SPSS 27 进行动态全量核对。"""
    import os

    if os.getenv("RUN_LIVE_SPSS_PARITY") != "1":
        pytest.skip("默认走黄金基准回归测试；设 RUN_LIVE_SPSS_PARITY=1 可执行 26s 实机 SPSS 动态核对")

    cfg = load_config()
    if not (cfg.spss_executable_path and cfg.spss_executable_path.exists()):
        pytest.skip("本机未安装 IBM SPSS Statistics")

    cdf, var_labels, val_labels = _load_cleaned_sample()
    has_process = bool(cfg.process_macro_path and cfg.process_macro_path.exists())
    pipeline = AnalysisPipelineConfig(
        descriptives=DescriptivesConfig(
            categorical_vars=["Gender", "Group"],
            continuous_vars=["Motivation", "SelfEfficacy", "MentalHealth"],
        ),
        differences=[
            DifferenceConfig(test_type="independent_t", group_var="Group", group_values=(1, 2), dependent_vars=["PostTest"]),
            DifferenceConfig(test_type="paired_t", paired_vars=[("PreTest", "PostTest")]),
        ],
        correlations=[
            CorrelationConfig(variables=["Motivation", "SelfEfficacy", "MentalHealth"], method="pearson"),
        ],
        regressions=[
            RegressionConfig(
                dependent_var="MentalHealth",
                blocks=[["Gender", "Group"], ["Motivation", "SelfEfficacy"]],
                include_vif=True,
            )
        ],
        mediations=[
            MediationConfig(
                x="Motivation",
                mediators=["SelfEfficacy"],
                y="MentalHealth",
                bootstrap_samples=5000,
                run_process=has_process,
            )
        ],
    )

    native = run_native_statistics(cdf, pipeline, var_labels=var_labels, value_labels=val_labels)
    runner = SPSSRunner(cfg)
    res = runner.run_silent(cdf, pipeline, variable_labels=var_labels, value_labels=val_labels, run_dir=tmp_path)
    assert res.success is True
    spss = parse_oms_xml_file(res.xml_path)
    if has_process and res.process_txt_path and res.outputs_ready.get("process_txt"):
        spss.mediations = parse_process_txt_file(res.process_txt_path)

    for test_t in ("independent_t", "paired_t"):
        n_d = next(d for d in native.differences if d.test_type == test_t)
        s_d = next(d for d in spss.differences if d.test_type == test_t)
        assert abs(abs(n_d.statistic) - abs(s_d.statistic)) < 1e-4
        assert abs(n_d.p_value - s_d.p_value) < 1e-4

    if spss.mediations:
        nm, sm = native.mediations[0], spss.mediations[0]
        assert abs(nm.a - sm.a) < 1e-4
        assert abs(nm.b - sm.b) < 1e-4
        assert abs(nm.c - sm.c) < 1e-4
        assert abs(nm.c_prime - sm.c_prime) < 1e-4
        assert nm.conclusion == sm.conclusion


def test_api_run_native_and_instant_svg_preview(tmp_path: Path) -> None:
    """端到端测试：内置秒算端点 /api/step4/run-native 与 <1ms 纯 SVG 预览端点。"""
    from fastapi.testclient import TestClient
    from src.api.server import create_app
    from src.config import AppConfig

    app = create_app(config=AppConfig(workspace_dir=tmp_path), env_path=tmp_path / ".env")
    client = TestClient(app)

    s1 = client.post("/api/step1/load-demo").json()
    by_orig = {m["original_name"]: m["spss_name"] for m in s1["dataset"]["mappings"]}
    assert client.post(
        "/api/step2/clean-diagnose",
        json={
            "rules": {
                "duration_column": by_orig["作答时长(秒)"],
                "min_duration_seconds": 30.0,
                "max_consecutive_same": 8,
                "drop_zero_variance": True,
                "attention_checks": [{"column": by_orig["注意力检测题_本题请选3"], "expected_value": 3}],
                "max_missing_ratio": 0.2,
                "dimensions": s1["dimensions"],
            }
        },
    ).status_code == 200

    assert client.post(
        "/api/step3/compile",
        json={
            "descriptives": {
                "categorical_vars": [by_orig["性别"]],
                "continuous_vars": ["Motivation", "SelfEfficacy", "MentalHealth"],
            },
            "differences": [
                {"test_type": "independent_t", "group_var": by_orig["组别"], "dependent_vars": [by_orig["后测总分"]]}
            ],
            "correlations": [{"variables": ["Motivation", "SelfEfficacy", "MentalHealth"], "method": "pearson"}],
            "regressions": [{"dependent_var": "MentalHealth", "blocks": [["Motivation", "SelfEfficacy"]], "include_vif": True}],
            "mediations": [{"x": "Motivation", "mediators": ["SelfEfficacy"], "y": "MentalHealth"}],
        },
    ).status_code == 200

    r_nat = client.post("/api/step4/run-native")
    assert r_nat.status_code == 200
    snap = r_nat.json()
    assert snap["engine_mode"] == "native"
    assert snap["compute_elapsed_ms"] is not None and snap["compute_elapsed_ms"] < 1000.0
    assert len(snap["parsed_bundle"]["mediations"]) == 1
    assert len(snap["charts"]) >= 2

    # 纯矢量 SVG 中介图与统计图预览端点
    r_med_svg = client.get("/api/step5/plot/0/svg")
    assert r_med_svg.status_code == 200
    assert "image/svg+xml" in r_med_svg.headers["content-type"]
    assert "<svg" in r_med_svg.text

    first_chart_id = snap["charts"][0]["id"]
    r_ch_svg = client.get(f"/api/step5/charts/{first_chart_id}/svg")
    assert r_ch_svg.status_code == 200
    assert "image/svg+xml" in r_ch_svg.headers["content-type"]
    assert "<svg" in r_ch_svg.text

    # 导出全套（含 Word + PNG + SVG + ZIP）
    r_exp = client.post("/api/step5/export-all", json={"target_dir": str(tmp_path / "out")})
    assert r_exp.status_code == 200
    assert Path(r_exp.json()["export_artifacts"]["docx"]).exists()
    assert Path(r_exp.json()["export_artifacts"]["zip"]).exists()
