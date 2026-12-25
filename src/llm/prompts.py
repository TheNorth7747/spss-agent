"""三类核心提示词模板与强约束输出 Schema。"""

from __future__ import annotations

import json
from typing import Optional

from pydantic import BaseModel, Field

from src.schemas.analysis import AnalysisPipelineConfig
from src.schemas.cleaning import ScaleDimensionConfig, VariableMapping
from src.schemas.results import ParsedAnalysisBundle


class ScaleStructureSuggestion(BaseModel):
    """LLM 识别的量表维度与反向计分题建议。"""

    dimensions: list[ScaleDimensionConfig] = Field(default_factory=list)
    attention_check_columns: list[str] = Field(default_factory=list)
    notes: Optional[str] = None


class DualPerspectiveInterpretation(BaseModel):
    """基于精确结果 JSON 生成的双视角解读。"""

    academic_text: str = Field(..., description="可直接粘贴至教育心理学论文第四章的规范学术描述")
    plain_summary: str = Field(..., description="面向研究者的通俗结论速览")


def build_scale_mapping_prompts(
    mappings: list[VariableMapping],
    scale_description: str,
) -> tuple[str, str]:
    """Prompt 1：量表题项说明 -> 维度与反向计分题 JSON（紧凑契约，大幅节省 Token）。"""
    vars_summary = [
        {"spss_name": m.spss_name, "original_name": m.original_name, "measure": m.measure}
        for m in mappings
    ]
    system_prompt = (
        "你是教育心理学心理测量专家。根据问卷字段列表与量表说明，识别量表维度、所属题项与反向计分题。\n"
        "严格输出纯 JSON（不要额外解释），结构如下：\n"
        '{"dimensions":[{"name":"英文合法SPSS变量名如Motivation","label":"中文维度名","items":["Q1","Q2"],'
        '"reverse_items":["Q3"],"min_val":1,"max_val":5,"aggregation":"mean"}],'
        '"attention_check_columns":["Attn_1"],"notes":"可选说明"}'
    )
    user_prompt = (
        f"字段列表：{json.dumps(vars_summary, ensure_ascii=False, separators=(',', ':'))}\n"
        f"量表说明：{scale_description}"
    )
    return system_prompt, user_prompt


def build_analysis_plan_prompts(
    available_variables: list[dict[str, str]],
    research_request: str,
) -> tuple[str, str]:
    """Prompt 2：自然语言研究设计 -> AnalysisPipelineConfig JSON（精简契约，较完整 Schema 缩减 ~13×）。"""
    system_prompt = (
        "你是教育心理学实证统计顾问。将研究者需求转为严格 JSON 分析配置；"
        "所有变量名必须严格取自可用变量的 spss_name，未提及的模块留 null 或 []。\n"
        "多分类自变量中介需设 x_type='multicategorical' 且 x_is_multicategorical=true。\n"
        "严格输出纯 JSON，结构如下：\n"
        '{"descriptives":{"categorical_vars":["Gender"],"continuous_vars":["Motivation"]}|null,'
        '"differences":[{"test_type":"independent_t|paired_t|oneway_anova|ancova","group_var":"Group",'
        '"group_values":[1,2],"dependent_vars":["PostTest"],"paired_vars":[["Pre","Post"]],'
        '"covariates":[],"posthoc":"LSD|BONFERRONI|TUKEY|SCHEFFE|GH|NONE"}],'
        '"correlations":[{"variables":["Motivation","SelfEfficacy"],"method":"pearson|spearman","two_tailed":true}],'
        '"regressions":[{"dependent_var":"MentalHealth","blocks":[["Gender"],["Motivation"]],"include_vif":true,"standardized":true}],'
        '"mediations":[{"x":"Motivation","mediators":["SelfEfficacy"],"y":"MentalHealth","covariates":[],'
        '"x_type":"continuous|binary|multicategorical","x_is_multicategorical":false,'
        '"standardize_continuous":false,"bootstrap_samples":5000,"model_number":4,"run_process":true,"confidence_level":95}],'
        '"include_spss_charts":false}'
    )
    user_prompt = (
        f"可用变量：{json.dumps(available_variables, ensure_ascii=False, separators=(',', ':'))}\n"
        f"研究需求：{research_request}"
    )
    return system_prompt, user_prompt


def build_interpretation_prompts(
    bundle: ParsedAnalysisBundle,
    var_labels: Optional[dict[str, str]] = None,
) -> tuple[str, str]:
    """Prompt 3：精确结果 JSON -> 论文学术描述 + 通俗结论速览（紧凑序列化 + 零数值幻觉纪律）。"""
    system_prompt = (
        "你是教育心理学核心期刊审稿人兼写作助手。仅依据输入的确定性统计结果 JSON 撰写双视角解读。\n"
        "硬性纪律：文中每一个统计数值（均值、标准差、t/F/β/R²/p/BootCI/效应占比）必须严格来源于输入 JSON，严禁估算或编造。\n"
        '严格输出纯 JSON：{"academic_text":"可直接用于论文第四章的APA/中文心理学规范学术段落","plain_summary":"面向研究者的通俗核心结论速览"}'
    )
    payload = {
        "var_labels": var_labels or {},
        "results": bundle.model_dump(mode="json", exclude_none=True),
    }
    user_prompt = (
        f"统计结果JSON：{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}"
    )
    return system_prompt, user_prompt
