"""M3/M4 解析器、中介判定、SPSS 调度与 LLM 客户端单元测试。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from src.config import AppConfig
from src.core.parsers.oms_xml_parser import parse_oms_xml_file
from src.core.parsers.process_txt_parser import (
    ProcessParseError,
    determine_mediation_conclusion,
    parse_process_txt,
    parse_process_txt_file,
)
from src.core.spss_runner import SPSSRunner
from src.llm.client import LLMClient, audit_narrative_numbers
from src.schemas.analysis import AnalysisPipelineConfig, DescriptivesConfig, MediationConfig
from src.schemas.results import MediationConclusion, ParsedAnalysisBundle

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_oms_xml_parser_all_modules() -> None:
    bundle = parse_oms_xml_file(FIXTURES_DIR / "sample_oms_output.xml")

    assert bundle.descriptives is not None
    assert len(bundle.descriptives.frequencies) == 1
    assert bundle.descriptives.frequencies[0].total_n == 188
    assert len(bundle.descriptives.descriptives) == 3

    # 独立样本 T 检验 + 单因素 ANOVA + ANCOVA
    assert len(bundle.differences) == 3
    ttest = next(d for d in bundle.differences if d.test_type == "independent_t")
    assert ttest.statistic == pytest.approx(5.357, abs=1e-3)
    assert ttest.effect_size is not None and ttest.effect_size > 0.7

    anova = next(d for d in bundle.differences if d.test_type == "oneway_anova")
    assert anova.statistic == pytest.approx(14.93, abs=1e-2)
    assert anova.effect_size == pytest.approx(11.20 / 80.58, abs=1e-3)

    ancova = next(d for d in bundle.differences if d.test_type == "ancova")
    assert ancova.statistic == pytest.approx(24.65, abs=1e-2)
    assert ancova.effect_size == pytest.approx(0.118, abs=1e-3)

    # 相关矩阵
    assert len(bundle.correlations) == 1
    cm = bundle.correlations[0]
    assert cm.matrix["Motivation"]["SelfEfficacy"] == pytest.approx(0.542, abs=1e-3)
    assert cm.means["MentalHealth"] == pytest.approx(3.85, abs=1e-2)

    # 分层回归
    assert len(bundle.regressions) == 2
    assert bundle.regressions[0].r_squared == pytest.approx(0.236, abs=1e-3)
    assert bundle.regressions[1].delta_r_squared == pytest.approx(0.176, abs=1e-3)
    assert bundle.regressions[1].predictors[1].vif == pytest.approx(1.416, abs=1e-3)


def test_process_txt_parser_four_mediation_conclusions() -> None:
    # 1. 不显著
    r_ns = parse_process_txt_file(FIXTURES_DIR / "process_not_significant.txt")[0]
    assert r_ns.conclusion == MediationConclusion.NOT_SIGNIFICANT
    assert r_ns.boot_llci < 0 < r_ns.boot_ulci

    # 2. 完全中介
    r_full = parse_process_txt_file(FIXTURES_DIR / "process_full_mediation.txt")[0]
    assert r_full.conclusion == MediationConclusion.FULL_MEDIATION
    assert r_full.c_prime_p >= 0.05
    assert r_full.boot_llci > 0

    # 3. 部分中介含效应占比
    r_part = parse_process_txt_file(FIXTURES_DIR / "process_partial_mediation.txt")[0]
    assert r_part.conclusion == MediationConclusion.PARTIAL_MEDIATION
    expected_pct = round((0.2401 / 0.4341) * 100.0, 2)
    assert r_part.effect_ratio_pct == pytest.approx(expected_pct, abs=0.05)

    # 4. 遮掩效应
    r_supp = parse_process_txt_file(FIXTURES_DIR / "process_suppression.txt")[0]
    assert r_supp.conclusion == MediationConclusion.SUPPRESSION_EFFECT
    expected_supp = round(abs(-0.1380 / 0.3500) * 100.0, 2)
    assert r_supp.suppression_ratio_pct == pytest.approx(expected_supp, abs=0.05)
    assert r_supp.warning_note is not None


def test_determine_mediation_conclusion_edge_cases() -> None:
    conc, ratio, supp, _ = determine_mediation_conclusion(0.20, 0.05, 0.35, 0.50, 0.30, 0.002)
    assert conc == MediationConclusion.PARTIAL_MEDIATION
    assert ratio == 40.0
    assert supp is None

    with pytest.raises(ProcessParseError):
        parse_process_txt("   ")


def test_spss_runner_manual_and_mock_silent(tmp_path: Path) -> None:
    cfg = AppConfig(workspace_dir=tmp_path)
    runner = SPSSRunner(cfg)
    df = pd.DataFrame({"Gender": [1, 2, 1, 2], "Motivation": [3.5, 4.0, 3.2, 4.5]})
    pipeline = AnalysisPipelineConfig(
        descriptives=DescriptivesConfig(categorical_vars=["Gender"], continuous_vars=["Motivation"]),
        mediations=[MediationConfig(x="Gender", mediators=["Motivation"], y="Motivation", run_process=True)],
    )

    res_b = runner.prepare_manual_bundle(df, pipeline, prefer_sav=False)
    assert res_b.success is True
    assert res_b.syntax_path.exists()
    assert res_b.data_path.exists()
    assert res_b.outputs_ready["xml"] is False

    # 模拟写出文件并校验就绪
    res_b.xml_path.write_text("<outputTree/>", encoding="utf-8")
    assert res_b.process_txt_path is not None
    res_b.process_txt_path.write_text("dummy", encoding="utf-8")
    ready = runner.check_outputs_ready(res_b.xml_path, res_b.process_txt_path)
    assert ready == {"xml": True, "process_txt": True}

    # Mock 模式 A（模拟 PROCESS 未安装报错触发降级提示）
    fake_exe = tmp_path / "stats.exe"
    fake_exe.write_text("exe", encoding="utf-8")
    cfg_auto = AppConfig(workspace_dir=tmp_path, spss_executable_path=fake_exe)
    runner_auto = SPSSRunner(cfg_auto)

    def _fake_run(*args, **kwargs):
        return SimpleNamespace(returncode=0, stdout="", stderr="Error: PROCESS macro unrecognized")

    with patch("src.core.spss_runner.subprocess.run", side_effect=_fake_run):
        res_a = runner_auto.run_silent(df, pipeline, run_dir=res_b.run_dir)
    assert res_a.process_missing_warning is True
    assert "PROCESS" in res_a.message


def test_llm_client_json_retry_and_audit() -> None:
    responses = [
        "not valid json",
        json.dumps(
            {
                "academic_text": "部分中介效应显著，间接效应为 0.2401，95% CI 为 [0.1610, 0.3260]。",
                "plain_summary": "学习动机通过自我效能感部分影响心理健康。",
            },
            ensure_ascii=False,
        ),
    ]

    class _FakeCompletions:
        def create(self, **kwargs):
            txt = responses.pop(0)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=txt))])

    fake_openai = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    client = LLMClient(client=fake_openai)

    med = parse_process_txt_file(FIXTURES_DIR / "process_partial_mediation.txt")[0]
    bundle = ParsedAnalysisBundle(mediations=[med])
    interp = client.generate_result_interpretation(bundle)
    assert "0.2401" in interp.academic_text
    assert audit_narrative_numbers(interp.academic_text, bundle) == []
