"""数据映射、清洗规则与本地诊断报告 Schema（Pydantic v2）。"""

from __future__ import annotations

from typing import Literal, Optional, Union

from pydantic import BaseModel, Field, model_validator


class VariableMapping(BaseModel):
    """原始问卷题干到合法 SPSS 变量的映射定义。"""

    original_name: str = Field(..., min_length=1, description="原始列名/中文题干")
    spss_name: str = Field(..., min_length=1, description="合法 SPSS 变量名")
    label: Optional[str] = Field(default=None, description="SPSS 变量标签")
    value_labels: dict[Union[int, str], str] = Field(
        default_factory=dict,
        description="选项数值到中文标签的映射",
    )
    measure: Literal["nominal", "ordinal", "scale"] = "scale"
    role: Literal["meta", "demographic", "item", "score", "attention"] = "item"

    @model_validator(mode="after")
    def _default_label(self) -> "VariableMapping":
        if not self.label:
            self.label = self.original_name
        return self


class ScaleDimensionConfig(BaseModel):
    """量表维度配置（含反向计分与均分/总分合成）。"""

    name: str = Field(..., min_length=1, description="合成后的维度变量名")
    label: Optional[str] = Field(default=None, description="维度中文标签")
    items: list[str] = Field(..., min_length=1, description="包含的题项变量名列表")
    reverse_items: list[str] = Field(default_factory=list, description="需要反向计分的题项列表")
    min_val: float = Field(default=1.0, description="量表最小值")
    max_val: float = Field(default=5.0, description="量表最大值")
    aggregation: Literal["mean", "sum"] = Field(default="mean", description="维度合成方式")

    @model_validator(mode="after")
    def _validate_dimension(self) -> "ScaleDimensionConfig":
        if self.max_val <= self.min_val:
            raise ValueError("max_val 必须严格大于 min_val")
        invalid_rev = [it for it in self.reverse_items if it not in self.items]
        if invalid_rev:
            raise ValueError(f"反向计分题项不在 items 列表中: {invalid_rev}")
        if not self.label:
            self.label = self.name
        return self


class AttentionCheckRule(BaseModel):
    """注意力检测题（测谎题）校验规则。"""

    column: str = Field(..., min_length=1, description="测谎题变量名")
    expected_value: Union[int, float, str] = Field(..., description="唯一正确答案")


class CleaningRuleConfig(BaseModel):
    """问卷数据清洗规则配置。"""

    duration_column: Optional[str] = Field(default=None, description="作答时长列名（秒）")
    min_duration_seconds: Optional[float] = Field(
        default=None,
        ge=0,
        description="最短有效作答时长（秒），低于该值剔除",
    )
    min_duration_median_ratio: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="作答时长低于中位数指定比例（0~1）时剔除",
    )
    straight_lining_columns: list[str] = Field(
        default_factory=list,
        description="参与直线作答与零方差检测的量表题项列表（留空则自动使用所有维度题项）",
    )
    max_consecutive_same: Optional[int] = Field(
        default=None,
        ge=2,
        description="最长连续相同选项数阈值，达到或超过该值剔除",
    )
    drop_zero_variance: bool = Field(
        default=True,
        description="是否剔除量表题项行标准差为 0 的全选同值废卷",
    )
    attention_checks: list[AttentionCheckRule] = Field(
        default_factory=list,
        description="注意力检测题（测谎题）规则列表",
    )
    max_missing_ratio: Optional[float] = Field(
        default=0.2,
        ge=0.0,
        le=1.0,
        description="单行缺失值比例上限，严格高于该比例则剔除",
    )
    missing_imputation: Literal["none", "mean", "median", "mode"] = Field(
        default="none",
        description="对保留样本的缺失值填补方式",
    )
    dimensions: list[ScaleDimensionConfig] = Field(
        default_factory=list,
        description="量表维度配置（用于反向计分与维度合成）",
    )
    variable_mappings: list[VariableMapping] = Field(
        default_factory=list,
        description="变量映射与标签信息（用于生成 SPSS 清洗语法）",
    )


class CleaningSummary(BaseModel):
    """数据清洗执行结果摘要。"""

    total_rows: int = Field(..., ge=0)
    valid_rows: int = Field(..., ge=0)
    removed_total: int = Field(..., ge=0)
    removed_by_reason: dict[str, int] = Field(default_factory=dict)
    removed_row_indices: list[int] = Field(default_factory=list)
    removed_reasons_per_row: dict[int, list[str]] = Field(default_factory=dict)
    reversed_items: list[str] = Field(default_factory=list)
    computed_dimensions: list[str] = Field(default_factory=list)


class ItemReliabilityStat(BaseModel):
    """单个题项的信度统计。"""

    item: str
    citc: float = Field(..., description="校正项总计相关性 (Corrected Item-Total Correlation)")
    alpha_if_deleted: float = Field(..., description="删除该题后的 Cronbach's α")
    suggest_delete: bool = Field(default=False, description="是否建议删除该题以提升信度")


class DimensionReliabilityReport(BaseModel):
    """单个量表维度的信度诊断报告。"""

    dimension: str
    label: Optional[str] = None
    n_items: int
    n_valid: int
    cronbach_alpha: float
    items: list[ItemReliabilityStat] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class ValidityReport(BaseModel):
    """效度预检报告（KMO 与 Bartlett 球形检验）。"""

    kmo: float
    kmo_per_item: dict[str, float] = Field(default_factory=dict)
    bartlett_chi2: float
    bartlett_df: int
    bartlett_p: float
    n_items: int
    n_valid: int


class DistributionStat(BaseModel):
    """连续变量/维度的分布预检统计。"""

    variable: str
    n_valid: int
    mean: float
    std: float
    skewness: float
    kurtosis: float
    outlier_count_3sigma: int
    outlier_count_iqr: int = Field(default=0, description="箱线图 1.5*IQR 极端值计数")
    min_val: float
    max_val: float


class DiagnosticsReport(BaseModel):
    """完整本地确定性诊断报告。"""

    reliability: list[DimensionReliabilityReport] = Field(default_factory=list)
    validity: Optional[ValidityReport] = None
    distributions: list[DistributionStat] = Field(default_factory=list)
