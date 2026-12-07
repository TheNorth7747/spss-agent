"""SPSS 语法编译器：严格变量名防注入校验、Jinja2 模板渲染与 OMS 闭合校验。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional, Union

from jinja2 import Environment, FileSystemLoader

from src.config import PROJECT_ROOT
from src.core.data_loader import SPSS_RESERVED_KEYWORDS, VALID_SPSS_NAME_RE
from src.schemas.analysis import (
    AnalysisPipelineConfig,
    CorrelationConfig,
    DescriptivesConfig,
    DifferenceConfig,
    MediationConfig,
    RegressionConfig,
)
from src.schemas.cleaning import CleaningRuleConfig

_OMS_START_RE = re.compile(
    r"(?is)^\s*OMS\b(.*?)\.(?:\s|$)",
    re.MULTILINE,
)
_OMS_END_RE = re.compile(
    r"(?is)^\s*OMSEND\b(.*?)\.(?:\s|$)",
    re.MULTILINE,
)
_OMS_TAG_RE = re.compile(r"(?is)/TAG\s*=\s*(?:\[\s*)?'([^']+)'(?:\s*\])?")
_OMSEND_TAG_RE = re.compile(r"(?is)\bTAG\s*=\s*(?:\[\s*)?'([^']+)'(?:\s*\])?")


def spss_escape(value: Any) -> str:
    """转义 SPSS 单引号字符串（单引号替换为双单引号）。"""
    if value is None:
        return ""
    return str(value).replace("'", "''")


def _format_spss_literal(value: Union[int, float, str]) -> str:
    """将测谎题预期值格式化为 SPSS 字面量。"""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    text = str(value).strip()
    try:
        float(text)
        return text
    except ValueError:
        return f"'{spss_escape(text)}'"


def validate_spss_var_name(name: str, context: str = "变量") -> str:
    """校验单个变量名是否符合 SPSS 规范且不含保留字或注入字符。"""
    if not isinstance(name, str) or not name:
        raise ValueError(f"{context}名不能为空")
    if any(ch in name for ch in ("'", '"', ";", "\n", "\r", "\t", " ", "/", "=")):
        raise ValueError(f"非法 {context}名（包含危险或空白字符）: {name!r}")
    if not VALID_SPSS_NAME_RE.match(name):
        raise ValueError(
            f"非法 {context}名 {name!r}：必须以英文字母开头，仅含字母/数字/下划线，长度不超过 32"
        )
    if name.upper() in SPSS_RESERVED_KEYWORDS:
        raise ValueError(f"非法 {context}名 {name!r}：不能使用 SPSS 保留关键字")
    return name


def validate_pipeline_variables(pipeline: AnalysisPipelineConfig) -> None:
    """全面校验分析流水线中所有配置字段引用的 SPSS 变量名。"""
    if pipeline.cleaning:
        cl = pipeline.cleaning
        if cl.duration_column:
            validate_spss_var_name(cl.duration_column, "时长变量")
        for col in cl.straight_lining_columns:
            validate_spss_var_name(col, "直线检测题项")
        for chk in cl.attention_checks:
            validate_spss_var_name(chk.column, "测谎题变量")
        for vm in cl.variable_mappings:
            validate_spss_var_name(vm.spss_name, "映射变量")
        for dim in cl.dimensions:
            validate_spss_var_name(dim.name, "维度变量")
            for item in dim.items:
                validate_spss_var_name(item, "量表题项")

    if pipeline.descriptives:
        for v in pipeline.descriptives.categorical_vars:
            validate_spss_var_name(v, "分类描述变量")
        for v in pipeline.descriptives.continuous_vars:
            validate_spss_var_name(v, "连续描述变量")

    for diff in pipeline.differences:
        if diff.group_var:
            validate_spss_var_name(diff.group_var, "分组变量")
        for v in diff.dependent_vars:
            validate_spss_var_name(v, "因变量")
        for left, right in diff.paired_vars:
            validate_spss_var_name(left, "配对变量1")
            validate_spss_var_name(right, "配对变量2")
        for cov in diff.covariates:
            validate_spss_var_name(cov, "协变量")

    for corr in pipeline.correlations:
        for v in corr.variables:
            validate_spss_var_name(v, "相关变量")

    for reg in pipeline.regressions:
        validate_spss_var_name(reg.dependent_var, "回归因变量")
        for block in reg.blocks:
            for v in block:
                validate_spss_var_name(v, "回归自变量")

    for med in pipeline.mediations:
        validate_spss_var_name(med.x, "中介自变量 X")
        validate_spss_var_name(med.y, "中介因变量 Y")
        for m in med.mediators:
            validate_spss_var_name(m, "中介变量 M")
        for cov in med.covariates:
            validate_spss_var_name(cov, "中介协变量")


def validate_oms_balance(syntax: str) -> tuple[bool, list[str]]:
    """校验生成 SPSS 语法中的所有 OMS 与 OMSEND 是否严格成对闭合。"""
    errors: list[str] = []
    events: list[tuple[int, str, Optional[str]]] = []

    for m in _OMS_START_RE.finditer(syntax):
        tag_m = _OMS_TAG_RE.search(m.group(1))
        events.append((m.start(), "OMS", tag_m.group(1) if tag_m else None))

    for m in _OMS_END_RE.finditer(syntax):
        tag_m = _OMSEND_TAG_RE.search(m.group(1))
        events.append((m.start(), "OMSEND", tag_m.group(1) if tag_m else None))

    events.sort(key=lambda item: item[0])

    stack: list[Optional[str]] = []
    for _, kind, tag in events:
        if kind == "OMS":
            stack.append(tag)
        else:
            if not stack:
                errors.append(f"存在多余的 OMSEND（tag={tag!r}），缺少对应的 OMS")
                continue
            if tag is not None:
                if tag in stack:
                    # 弹出匹配标签（从栈顶向下查找）
                    idx = len(stack) - 1 - stack[::-1].index(tag)
                    stack.pop(idx)
                else:
                    errors.append(f"OMSEND TAG={tag!r} 未找到匹配的活跃 OMS")
            else:
                stack.pop()

    if stack:
        errors.append(f"存在未闭合的 OMS 块: {stack}")

    return len(errors) == 0, errors


def _build_reverse_specs(rules: CleaningRuleConfig) -> list[dict[str, Any]]:
    """构建反向计分模板参数，确保每个反向题仅反向一次。"""
    specs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for dim in rules.dimensions:
        is_int = (
            float(dim.min_val).is_integer()
            and float(dim.max_val).is_integer()
            and (dim.max_val - dim.min_val) <= 20
        )
        pairs_str = ""
        if is_int:
            lo = int(dim.min_val)
            hi = int(dim.max_val)
            pairs_str = " ".join(f"({v}={lo + hi - v})" for v in range(lo, hi + 1))

        for item in dim.reverse_items:
            if item in seen:
                continue
            seen.add(item)
            specs.append(
                {
                    "item": item,
                    "min_val": dim.min_val,
                    "max_val": dim.max_val,
                    "is_integer_scale": is_int,
                    "recode_pairs": pairs_str,
                }
            )
    return specs


def _resolve_process_txt_path(base_path: str, index: int, total: int) -> str:
    """为多个中介模型生成互不冲突的 PROCESS TXT 输出路径。"""
    if total <= 1 or index == 0:
        return base_path
    p = Path(base_path)
    return str(p.with_name(f"{p.stem}_{index + 1}{p.suffix or '.txt'}"))


class SyntaxBuilder:
    """基于 Jinja2 模板的 SPSS 语法编译器。"""

    def __init__(self, templates_dir: Optional[Union[str, Path]] = None) -> None:
        self.templates_dir = (
            Path(templates_dir)
            if templates_dir is not None
            else PROJECT_ROOT / "templates" / "spss"
        )
        self.env = Environment(
            loader=FileSystemLoader(str(self.templates_dir)),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.env.filters["spss_escape"] = spss_escape

    def render_cleaning(self, rules: CleaningRuleConfig) -> str:
        """渲染数据标签、清洗、反向计分与维度合成语法。"""
        scale_cols: list[str] = list(rules.straight_lining_columns)
        if not scale_cols:
            for dim in rules.dimensions:
                for it in dim.items:
                    if it not in scale_cols:
                        scale_cols.append(it)

        max_missing_count: Optional[int] = None
        if rules.max_missing_ratio is not None and scale_cols:
            max_missing_count = int(rules.max_missing_ratio * len(scale_cols))

        attention_ctx = [
            {
                "column": chk.column,
                "spss_literal": _format_spss_literal(chk.expected_value),
            }
            for chk in rules.attention_checks
        ]
        has_row_filters = bool(
            (rules.duration_column and rules.min_duration_seconds is not None)
            or attention_ctx
            or (max_missing_count is not None and scale_cols)
            or (rules.drop_zero_variance and len(scale_cols) >= 2)
        )
        tmpl = self.env.get_template("cleaning.sps.j2")
        return tmpl.render(
            variable_mappings=rules.variable_mappings,
            duration_column=rules.duration_column,
            min_duration_seconds=rules.min_duration_seconds,
            attention_checks=attention_ctx,
            scale_cols=scale_cols,
            max_missing_count=max_missing_count,
            drop_zero_variance=rules.drop_zero_variance,
            has_row_filters=has_row_filters,
            reverse_specs=_build_reverse_specs(rules),
            dimensions=rules.dimensions,
        ).strip()

    def render_descriptives(
        self,
        config: DescriptivesConfig,
        include_spss_charts: bool = False,
    ) -> str:
        """渲染样本表征（FREQUENCIES + DESCRIPTIVES）语法。"""
        tmpl = self.env.get_template("descriptives.sps.j2")
        return tmpl.render(
            categorical_vars=config.categorical_vars,
            continuous_vars=config.continuous_vars,
            include_spss_charts=include_spss_charts,
        ).strip()

    def render_difference(
        self,
        config: DifferenceConfig,
        include_spss_charts: bool = False,
    ) -> str:
        """渲染差异检验（独立t / 配对t / 单因素ANOVA / ANCOVA）语法。"""
        paired_left = [p[0] for p in config.paired_vars]
        paired_right = [p[1] for p in config.paired_vars]
        tmpl = self.env.get_template("difference.sps.j2")
        return tmpl.render(
            test_type=config.test_type,
            group_var=config.group_var,
            group_values=config.group_values,
            dependent_vars=config.dependent_vars,
            paired_left=paired_left,
            paired_right=paired_right,
            covariates=config.covariates,
            posthoc=config.posthoc,
            include_spss_charts=include_spss_charts,
        ).strip()

    def render_correlation(self, config: CorrelationConfig) -> str:
        """渲染相关分析语法。"""
        tmpl = self.env.get_template("correlation.sps.j2")
        return tmpl.render(
            variables=config.variables,
            method=config.method,
            two_tailed=config.two_tailed,
        ).strip()

    def render_regression(self, config: RegressionConfig) -> str:
        """渲染分层多元线性回归语法。"""
        tmpl = self.env.get_template("regression.sps.j2")
        return tmpl.render(
            dependent_var=config.dependent_var,
            blocks=config.blocks,
            include_vif=config.include_vif,
        ).strip()

    def render_mediation(
        self,
        config: MediationConfig,
        process_txt_path: str = "process_output.txt",
        oms_tag: str = "spss_agent_process",
    ) -> str:
        """渲染温忠麟三步法 + Hayes PROCESS Model 4（含独立 TEXT OMS）语法。"""
        vars_to_standardize: list[str] = []
        x_eff = config.x
        m_eff = list(config.mediators)
        y_eff = config.y
        covs_eff = list(config.covariates)

        if config.standardize_continuous:
            if config.x_type == "continuous" and not config.x_is_multicategorical:
                vars_to_standardize.append(config.x)
                x_eff = f"Z{config.x}"
            for m_var in config.mediators:
                vars_to_standardize.append(m_var)
            m_eff = [f"Z{m_var}" for m_var in config.mediators]
            vars_to_standardize.append(config.y)
            y_eff = f"Z{config.y}"

        tmpl = self.env.get_template("mediation_process.sps.j2")
        return tmpl.render(
            x_eff=x_eff,
            m_eff=m_eff,
            y_eff=y_eff,
            covs_eff=covs_eff,
            vars_to_standardize=vars_to_standardize,
            x_is_multicategorical=config.x_is_multicategorical,
            bootstrap_samples=config.bootstrap_samples,
            model_number=config.model_number,
            run_process=config.run_process,
            confidence_level=config.confidence_level,
            process_txt_path=process_txt_path,
            oms_tag=oms_tag,
        ).strip()

    def build_pipeline_syntax(self, pipeline: AnalysisPipelineConfig) -> str:
        """编译完整 SPSS 分析语法，校验变量名合法性与 OMS 成对闭合。"""
        validate_pipeline_variables(pipeline)

        data_file_type = ""
        if pipeline.data_file:
            suffix = Path(pipeline.data_file).suffix.lower()
            if suffix == ".sav":
                data_file_type = "sav"
            elif suffix in {".xlsx", ".xls"}:
                data_file_type = "xlsx"
            elif suffix == ".csv":
                data_file_type = "csv"

        cleaning_block = (
            self.render_cleaning(pipeline.cleaning) if pipeline.cleaning else ""
        )
        descriptives_block = (
            self.render_descriptives(
                pipeline.descriptives,
                include_spss_charts=pipeline.include_spss_charts,
            )
            if pipeline.descriptives
            else ""
        )
        difference_blocks = [
            self.render_difference(
                diff,
                include_spss_charts=pipeline.include_spss_charts,
            )
            for diff in pipeline.differences
        ]
        correlation_blocks = [
            self.render_correlation(corr) for corr in pipeline.correlations
        ]
        regression_blocks = [
            self.render_regression(reg) for reg in pipeline.regressions
        ]
        total_med = len(pipeline.mediations)
        mediation_blocks = [
            self.render_mediation(
                med,
                process_txt_path=_resolve_process_txt_path(
                    pipeline.process_txt_path, idx, total_med
                ),
                oms_tag=f"spss_agent_process_{idx + 1}",
            )
            for idx, med in enumerate(pipeline.mediations)
        ]

        wrapper = self.env.get_template("base_oms_wrapper.sps.j2")
        syntax = wrapper.render(
            data_file=pipeline.data_file,
            data_file_type=data_file_type,
            process_macro_path=pipeline.process_macro_path,
            output_xml_path=pipeline.output_xml_path,
            save_cleaned_data_path=pipeline.save_cleaned_data_path,
            spv_output_path=pipeline.spv_output_path,
            cleaning_block=cleaning_block,
            descriptives_block=descriptives_block,
            difference_blocks=difference_blocks,
            correlation_blocks=correlation_blocks,
            regression_blocks=regression_blocks,
            mediation_blocks=mediation_blocks,
        )

        is_balanced, errors = validate_oms_balance(syntax)
        if not is_balanced:
            raise ValueError(f"生成的 SPSS 语法 OMS 闭合校验失败: {'; '.join(errors)}")

        return syntax
