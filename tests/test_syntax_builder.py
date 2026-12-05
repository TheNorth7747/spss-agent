"""M2 SPSS 语法编译器单元测试：变量校验、五大模块语法、双轨 OMS 闭合与 /mcx=1 注入。"""

from __future__ import annotations

import pytest

from src.core.syntax_builder import (
    SyntaxBuilder,
    validate_oms_balance,
    validate_spss_var_name,
)
from src.schemas.analysis import (
    AnalysisPipelineConfig,
    CorrelationConfig,
    DescriptivesConfig,
    DifferenceConfig,
    MediationConfig,
    RegressionConfig,
)
from src.schemas.cleaning import (
    AttentionCheckRule,
    CleaningRuleConfig,
    ScaleDimensionConfig,
    VariableMapping,
)


def test_variable_name_validation_rejects_injection_and_keywords() -> None:
    assert validate_spss_var_name("Motivation_1") == "Motivation_1"
    for bad in ["ALL", "with", "123var", "bad; DROP", "bad'name", "a b", ""]:
        with pytest.raises(ValueError):
            validate_spss_var_name(bad)


def test_oms_balance_checker() -> None:
    ok_sps = (
        "OMS /SELECT TABLES /DESTINATION FORMAT=XML OUTFILE='a.xml' /TAG='t1'.\n"
        "OMS /SELECT TEXTS /DESTINATION FORMAT=TEXT OUTFILE='b.txt' /TAG='t2'.\n"
        "OMSEND TAG=['t2'].\n"
        "OMSEND TAG=['t1'].\n"
    )
    balanced, errs = validate_oms_balance(ok_sps)
    assert balanced is True
    assert errs == []

    bad_sps = "OMS /SELECT TABLES /DESTINATION FORMAT=XML OUTFILE='a.xml' /TAG='t1'.\n"
    balanced2, errs2 = validate_oms_balance(bad_sps)
    assert balanced2 is False
    assert len(errs2) == 1


def test_full_pipeline_syntax_and_dual_track_oms() -> None:
    pipeline = AnalysisPipelineConfig(
        data_file="D:/data/survey.sav",
        output_xml_path="D:/out/oms.xml",
        process_txt_path="D:/out/process.txt",
        process_macro_path="C:/SPSS/process.sps",
        cleaning=CleaningRuleConfig(
            duration_column="Duration",
            min_duration_seconds=30,
            attention_checks=[AttentionCheckRule(column="CheckQ", expected_value=3)],
            variable_mappings=[
                VariableMapping(
                    original_name="学习'兴趣'题1",
                    spss_name="Q1",
                    value_labels={1: "非常不同意", 5: "非常同意"},
                )
            ],
            dimensions=[
                ScaleDimensionConfig(
                    name="Motivation",
                    label="学习动机",
                    items=["Q1", "Q2", "Q3"],
                    reverse_items=["Q3"],
                    min_val=1,
                    max_val=5,
                )
            ],
        ),
        descriptives=DescriptivesConfig(
            categorical_vars=["Gender"],
            continuous_vars=["Motivation", "MentalHealth"],
        ),
        differences=[
            DifferenceConfig(
                test_type="independent_t",
                group_var="Group",
                group_values=(1, 2),
                dependent_vars=["PostScore"],
            ),
            DifferenceConfig(
                test_type="ancova",
                group_var="Group",
                dependent_vars=["PostScore"],
                covariates=["PreScore"],
            ),
        ],
        correlations=[
            CorrelationConfig(variables=["Motivation", "SelfEfficacy", "MentalHealth"])
        ],
        regressions=[
            RegressionConfig(
                dependent_var="MentalHealth",
                blocks=[["Gender"], ["Motivation", "SelfEfficacy"]],
                include_vif=True,
            )
        ],
        mediations=[
            MediationConfig(
                x="Group",
                mediators=["SelfEfficacy"],
                y="MentalHealth",
                covariates=["PreScore"],
                x_type="multicategorical",
                standardize_continuous=True,
                bootstrap_samples=5000,
            )
        ],
    )

    builder = SyntaxBuilder()
    syntax = builder.build_pipeline_syntax(pipeline)

    balanced, errs = validate_oms_balance(syntax)
    assert balanced is True, errs

    assert "FORMAT=OXML" in syntax
    assert "INSERT FILE='C:/SPSS/process.sps'." in syntax
    assert "RECODE Q3 (1=5) (2=4) (3=3) (4=2) (5=1)" in syntax
    assert "COMPUTE Motivation = MEAN(Q1, Q2, Q3)." in syntax
    assert "T-TEST GROUPS=Group(1 2)" in syntax
    assert "UNIANOVA PostScore BY Group WITH PreScore" in syntax
    assert "CORRELATIONS" in syntax
    assert "COLLIN TOL" in syntax
    # 多分类 X 注入 /mcx=1，且禁止对 Group 标准化
    assert "/mcx=1" in syntax
    assert "/cov=PreScore" in syntax
    assert "DESCRIPTIVES VARIABLES=SelfEfficacy MentalHealth" in syntax
    assert "ZGroup" not in syntax
    assert "/SELECT TEXTS" in syntax
    assert "FORMAT=TEXT" in syntax
