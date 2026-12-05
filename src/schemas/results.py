"""标准化统计结果 Schema（Pydantic v2）。"""

from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class MediationConclusion(str, Enum):
    """中介效应确定性判定结论枚举。"""

    NOT_SIGNIFICANT = "NOT_SIGNIFICANT"
    FULL_MEDIATION = "FULL_MEDIATION"
    PARTIAL_MEDIATION = "PARTIAL_MEDIATION"
    SUPPRESSION_EFFECT = "SUPPRESSION_EFFECT"


class FrequencyRow(BaseModel):
    """分类变量频数分布行。"""

    category: str
    count: int
    percent: float
    valid_percent: Optional[float] = None


class FrequencyTableResult(BaseModel):
    """单个分类变量频数分布表。"""

    variable: str
    label: Optional[str] = None
    rows: list[FrequencyRow] = Field(default_factory=list)
    total_n: int = 0


class DescriptiveRow(BaseModel):
    """连续变量描述统计行。"""

    variable: str
    n: int
    min_val: Optional[float] = None
    max_val: Optional[float] = None
    mean: float
    sd: float


class DescriptivesResult(BaseModel):
    """描述统计结果汇总。"""

    frequencies: list[FrequencyTableResult] = Field(default_factory=list)
    descriptives: list[DescriptiveRow] = Field(default_factory=list)


class GroupStat(BaseModel):
    """差异检验各分组描述统计。"""

    group: str
    n: int
    mean: float
    sd: float


class DifferenceTestResult(BaseModel):
    """差异检验结果（t 检验 / ANOVA / ANCOVA）。"""

    test_type: Literal["independent_t", "paired_t", "oneway_anova", "ancova"]
    dependent_var: str
    group_var: Optional[str] = None
    group_stats: list[GroupStat] = Field(default_factory=list)
    statistic_name: Literal["t", "F"]
    statistic: float
    df: Optional[float] = None
    df_between: Optional[float] = None
    df_within: Optional[float] = None
    p_value: float
    effect_size: Optional[float] = None
    effect_size_name: Optional[str] = None
    mean_diff: Optional[float] = None


class CorrelationCell(BaseModel):
    """相关矩阵单个单元格。"""

    var_x: str
    var_y: str
    r: float
    p_value: Optional[float] = None
    n: Optional[int] = None


class CorrelationMatrixResult(BaseModel):
    """相关分析矩阵结果。"""

    method: Literal["pearson", "spearman"] = "pearson"
    variables: list[str]
    matrix: dict[str, dict[str, float]] = Field(default_factory=dict)
    p_matrix: dict[str, dict[str, Optional[float]]] = Field(default_factory=dict)
    means: dict[str, float] = Field(default_factory=dict)
    sds: dict[str, float] = Field(default_factory=dict)
    cells: list[CorrelationCell] = Field(default_factory=list)


class RegressionPredictorResult(BaseModel):
    """回归模型单个预测变量系数。"""

    predictor: str
    b: float
    se: float
    beta: Optional[float] = None
    t: float
    p_value: float
    tolerance: Optional[float] = None
    vif: Optional[float] = None


class RegressionModelResult(BaseModel):
    """单个回归模型（或分层回归中的某一层）结果。"""

    model_index: int = 1
    dependent_var: str
    r: Optional[float] = None
    r_squared: float
    adj_r_squared: Optional[float] = None
    delta_r_squared: Optional[float] = None
    f_value: Optional[float] = None
    f_p_value: Optional[float] = None
    predictors: list[RegressionPredictorResult] = Field(default_factory=list)


class PathCoefficient(BaseModel):
    """中介路径系数明细。"""

    name: str
    from_var: Optional[str] = None
    to_var: Optional[str] = None
    effect: float
    se: Optional[float] = None
    t: Optional[float] = None
    p_value: Optional[float] = None
    llci: Optional[float] = None
    ulci: Optional[float] = None


class IndirectEffectResult(BaseModel):
    """单个中介变量的 Bootstrap 间接效应与判定结果。"""

    mediator: str
    effect: float
    boot_se: float
    boot_llci: float
    boot_ulci: float
    conclusion: MediationConclusion
    effect_ratio_pct: Optional[float] = None
    suppression_ratio_pct: Optional[float] = None
    conclusion_label_zh: Optional[str] = None
    warning_note: Optional[str] = None


class MediationResult(BaseModel):
    """中介效应检验标准化结果（温忠麟三步法 + Hayes PROCESS）。"""

    model_number: int = 4
    x: str
    y: str
    mediators: list[str] = Field(default_factory=list)
    sample_size: Optional[int] = None
    bootstrap_samples: int = 5000

    # 核心路径系数
    a: float
    a_se: Optional[float] = None
    a_t: Optional[float] = None
    a_p: Optional[float] = None

    b: float
    b_se: Optional[float] = None
    b_t: Optional[float] = None
    b_p: Optional[float] = None

    c: float
    c_se: Optional[float] = None
    c_t: Optional[float] = None
    c_p: Optional[float] = None

    c_prime: float
    c_prime_se: Optional[float] = None
    c_prime_t: Optional[float] = None
    c_prime_p: Optional[float] = None

    # 主间接效应与 Bootstrap 95% CI
    indirect_effect: float
    boot_se: float
    boot_llci: float
    boot_ulci: float

    # 确定性判定结论与效应占比
    conclusion: MediationConclusion
    effect_ratio_pct: Optional[float] = None
    suppression_ratio_pct: Optional[float] = None
    conclusion_label_zh: Optional[str] = None
    warning_note: Optional[str] = None
    suppression_ratio_pct: Optional[float] = None
    conclusion_label_zh: Optional[str] = None
    warning_note: Optional[str] = None

    paths: list[PathCoefficient] = Field(default_factory=list)
    indirect_effects: list[IndirectEffectResult] = Field(default_factory=list)
    regression_models: list[RegressionModelResult] = Field(default_factory=list)


class ParsedAnalysisBundle(BaseModel):
    """单次 SPSS 分析解析得到的完整结构化结果包。"""

    descriptives: Optional[DescriptivesResult] = None
    differences: list[DifferenceTestResult] = Field(default_factory=list)
    correlations: list[CorrelationMatrixResult] = Field(default_factory=list)
    regressions: list[RegressionModelResult] = Field(default_factory=list)
    mediations: list[MediationResult] = Field(default_factory=list)
