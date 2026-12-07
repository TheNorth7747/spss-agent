"""五大统计分析配置与总流水线 Schema（Pydantic v2）。"""

from __future__ import annotations

from typing import Literal, Optional, Union

from pydantic import BaseModel, Field, model_validator

from src.schemas.cleaning import CleaningRuleConfig


class DescriptivesConfig(BaseModel):
    """描述统计配置（分类频数 + 连续变量均值标准差）。"""

    categorical_vars: list[str] = Field(default_factory=list)
    continuous_vars: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _non_empty(self) -> "DescriptivesConfig":
        if not self.categorical_vars and not self.continuous_vars:
            raise ValueError("categorical_vars 与 continuous_vars 至少需提供一个变量")
        return self


class DifferenceConfig(BaseModel):
    """差异检验配置（独立样本 t、配对样本 t、单因素 ANOVA、协方差分析 ANCOVA）。"""

    test_type: Literal["independent_t", "paired_t", "oneway_anova", "ancova"]
    group_var: Optional[str] = Field(default=None, description="分组变量")
    group_values: tuple[Union[int, float], Union[int, float]] = Field(
        default=(1, 2),
        description="独立样本 t 检验两个分组编码",
    )
    dependent_vars: list[str] = Field(default_factory=list, description="因变量列表")
    paired_vars: list[tuple[str, str]] = Field(
        default_factory=list,
        description="配对样本 t 检验变量对 [(前测, 后测), ...]",
    )
    covariates: list[str] = Field(default_factory=list, description="ANCOVA 协变量（如前测分数）")
    posthoc: Literal["LSD", "BONFERRONI", "TUKEY", "SCHEFFE", "GH", "NONE"] = Field(
        default="LSD",
        description="单因素方差分析事后多重比较方法",
    )

    @model_validator(mode="after")
    def _validate_by_type(self) -> "DifferenceConfig":
        if self.test_type == "paired_t":
            if not self.paired_vars:
                raise ValueError("paired_t 必须提供 paired_vars")
        else:
            if not self.group_var:
                raise ValueError(f"{self.test_type} 必须提供 group_var")
            if not self.dependent_vars:
                raise ValueError(f"{self.test_type} 必须提供 dependent_vars")
        if self.test_type == "ancova" and not self.covariates:
            raise ValueError("ancova 必须提供至少一个 covariates（前测协变量）")
        return self


class CorrelationConfig(BaseModel):
    """相关分析配置（Pearson / Spearman）。"""

    variables: list[str] = Field(..., min_length=2)
    method: Literal["pearson", "spearman"] = "pearson"
    two_tailed: bool = True


class RegressionConfig(BaseModel):
    """分层多元线性回归配置。"""

    dependent_var: str = Field(..., min_length=1)
    blocks: list[list[str]] = Field(..., min_length=1, description="分层自变量列表")
    include_vif: bool = True
    standardized: bool = True

    @model_validator(mode="after")
    def _validate_blocks(self) -> "RegressionConfig":
        for idx, block in enumerate(self.blocks):
            if not block:
                raise ValueError(f"第 {idx + 1} 层自变量列表不能为空")
        return self


class MediationConfig(BaseModel):
    """中介效应检验配置（温忠麟三步法 + Hayes PROCESS Model 4）。"""

    x: str = Field(..., min_length=1, description="自变量 X")
    mediators: list[str] = Field(..., min_length=1, description="中介变量列表 M")
    y: str = Field(..., min_length=1, description="因变量 Y")
    covariates: list[str] = Field(default_factory=list, description="控制变量/协变量列表")
    x_type: Literal["continuous", "binary", "multicategorical"] = Field(
        default="continuous",
        description="自变量 X 类型（continuous/binary/multicategorical）",
    )
    x_is_multicategorical: bool = Field(
        default=False,
        description="X 是否为多分类变量（True 时自动注入 /mcx=1）",
    )
    standardize_continuous: bool = Field(
        default=False,
        description="是否对连续变量进行标准化（多分类/二分类 X 时禁止对 X 标准化）",
    )
    bootstrap_samples: int = Field(default=5000, ge=100, description="Bootstrap 抽样次数")
    model_number: int = Field(default=4, ge=1, description="PROCESS 模型编号，默认 Model 4")
    run_process: bool = Field(default=True, description="是否运行 Hayes PROCESS 宏")
    confidence_level: int = Field(default=95, ge=80, le=99, description="Bootstrap 置信水平")

    @model_validator(mode="after")
    def _sync_x_type(self) -> "MediationConfig":
        if self.x_is_multicategorical or self.x_type == "multicategorical":
            self.x_is_multicategorical = True
            self.x_type = "multicategorical"
        return self


class AnalysisPipelineConfig(BaseModel):
    """完整 SPSS 分析任务总配置。"""

    data_file: Optional[str] = Field(default=None, description="待读取的 SPSS 数据文件路径")
    output_xml_path: str = Field(default="oms_output.xml", description="OMS XML 输出文件路径")
    process_txt_path: str = Field(default="process_output.txt", description="PROCESS 文本输出路径")
    save_cleaned_data_path: Optional[str] = Field(
        default=None,
        description="清洗后数据另存路径（可选，SAVE OUTFILE）",
    )
    spv_output_path: Optional[str] = Field(
        default=None,
        description="SPSS 原生 .spv 输出文件路径（可选，OUTPUT SAVE）",
    )
    process_macro_path: Optional[str] = Field(
        default=None,
        description="Hayes PROCESS 宏 .sps 文件路径（可选，INSERT FILE）",
    )
    cleaning: Optional[CleaningRuleConfig] = None
    descriptives: Optional[DescriptivesConfig] = None
    differences: list[DifferenceConfig] = Field(default_factory=list)
    correlations: list[CorrelationConfig] = Field(default_factory=list)
    regressions: list[RegressionConfig] = Field(default_factory=list)
    mediations: list[MediationConfig] = Field(default_factory=list)
    include_spss_charts: bool = Field(
        default=False,
        description="是否在 SPSS 语法中同步生成原生统计图表（保留于 .spv）",
    )
