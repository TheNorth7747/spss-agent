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
    """Prompt 1：量表题项说明 -> 维度与反向计分题 JSON。"""
    vars_summary = [
        {"spss_name": m.spss_name, "original_name": m.original_name, "measure": m.measure}
        for m in mappings
    ]
    schema_json = json.dumps(ScaleStructureSuggestion.model_json_schema(), ensure_ascii=False, indent=2)
    system_prompt = (
        "你是教育心理学心理测量专家。根据用户提供的问卷字段列表与量表说明，识别量表各维度名称（合法 SPSS 英文变量名，如 Dim_Mot）、"
        "中文标签、所属题项 spss_name 列表、反向计分题项列表与量表最小/最大值。\n"
        "必须严格输出符合以下 JSON Schema 的纯 JSON，禁止输出 Markdown 代码块以外的多余解释：\n"
        f"{schema_json}"
    )
    user_prompt = (
        f"可用字段列表：\n{json.dumps(vars_summary, ensure_ascii=False, indent=2)}\n\n"
        f"用户提供的量表说明：\n{scale_description}"
    )
    return system_prompt, user_prompt


def build_analysis_plan_prompts(
    available_variables: list[dict[str, str]],
    research_request: str,
) -> tuple[str, str]:
    """Prompt 2：自然语言研究设计 -> AnalysisPipelineConfig JSON。"""
    schema_json = json.dumps(AnalysisPipelineConfig.model_json_schema(), ensure_ascii=False, indent=2)
    system_prompt = (
        "你是教育心理学实证统计顾问。将用户的自然语言研究设计转换为严格符合 AnalysisPipelineConfig 的 JSON 配置。\n"
        "注意：\n"
        "1. 所有变量名必须严格来自可用字段列表中的 spss_name；\n"
        "2. 中介配置中 mediators 必须是字符串列表；若 X 为多分类变量请设 x_type='multicategorical' 且 x_is_multicategorical=true；\n"
        "3. 只输出纯 JSON，严格遵循以下 JSON Schema：\n"
        f"{schema_json}"
    )
    user_prompt = (
        f"可用变量列表：\n{json.dumps(available_variables, ensure_ascii=False, indent=2)}\n\n"
        f"研究者分析需求：\n{research_request}"
    )
    return system_prompt, user_prompt


def build_interpretation_prompts(
    bundle: ParsedAnalysisBundle,
    var_labels: Optional[dict[str, str]] = None,
) -> tuple[str, str]:
    """Prompt 3：精确结果 JSON -> 论文学术描述 + 通俗结论速览（严禁编造数值）。"""
    schema_json = json.dumps(DualPerspectiveInterpretation.model_json_schema(), ensure_ascii=False, indent=2)
    system_prompt = (
        "你是教育心理学核心期刊审稿人兼写作助手。请仅依据输入的结构化统计结果 JSON 撰写双视角解读：\n"
        "1. academic_text：符合中国教育心理学 / APA 规范的论文第四章（研究结果）学术段落；\n"
        "2. plain_summary：面向非统计专业研究者的通俗核心结论速览。\n"
        "硬性纪律：文中引用的每一个统计数值（均值、标准差、t/F/β/R²/p/BootCI/效应占比）必须严格来源于输入 JSON，"
        "严禁自行估算、编造或篡改任何数字。\n"
        f"请严格输出符合以下 Schema 的纯 JSON：\n{schema_json}"
    )
    payload = {
        "var_labels": var_labels or {},
        "results": bundle.model_dump(mode="json"),
    }
    user_prompt = f"确定性统计结果 JSON：\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    return system_prompt, user_prompt
