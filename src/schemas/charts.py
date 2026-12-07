"""论文统计图表配置 Schema（支持自动伴生推荐图与自定义图表构建器）。"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

ChartType = Literal[
    "grouped_bar",
    "bar",
    "error_bar",
    "line",
    "boxplot",
    "scatter",
    "corr_heatmap",
]

ChartPalette = Literal[
    "academic_blue",
    "grayscale",
    "warm_academic",
    "soft_morandi",
]

AggregationType = Literal["mean", "sum", "count", "median"]


class ChartSpec(BaseModel):
    """单个论文统计图表配置规格。"""

    id: str = Field(default="", description="图表唯一标识")
    source: Literal["auto", "custom"] = Field(default="custom", description="来源：自动推荐或用户自定义")
    chart_type: ChartType = Field(..., description="图表类型")
    title: str = Field(default="", description="图表标题与 Word 图题")
    x_var: Optional[str] = Field(default=None, description="X 轴或分组变量")
    y_vars: list[str] = Field(default_factory=list, description="Y 轴数值/维度变量列表")
    hue_var: Optional[str] = Field(default=None, description="可选次分组对比变量")
    aggregation: AggregationType = Field(default="mean", description="统计聚合方式")
    palette: ChartPalette = Field(default="academic_blue", description="论文配色方案")
    show_values: bool = Field(default=False, description="是否在柱顶/折点显示数值标签")
    show_error_bars: bool = Field(default=False, description="是否显示 ±SD 误差棒")
    legend_position: Literal["bottom", "top_right", "none"] = Field(
        default="bottom",
        description="图例位置",
    )
    x_label: str = Field(default="", description="自定义 X 轴名称")
    y_label: str = Field(default="", description="自定义 Y 轴名称")
    included_in_export: bool = Field(default=True, description="是否纳入导出与 Word 报告插图")
    auto_bundle_ref: Optional[str] = Field(
        default=None,
        description="指向 ParsedAnalysisBundle 自动数据源（如 diff_multi / diff:0 / freq:0 / corr:0）",
    )
