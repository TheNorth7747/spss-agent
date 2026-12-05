"""OpenAI 协议统一客户端：支持 JSON Schema 强约束输出、自动重试与数值一致性核验。"""

from __future__ import annotations

import json
import re
from typing import Any, Optional, Type, TypeVar

from openai import OpenAI
from pydantic import BaseModel, ValidationError

from src.config import AppConfig
from src.llm.prompts import (
    DualPerspectiveInterpretation,
    ScaleStructureSuggestion,
    build_analysis_plan_prompts,
    build_interpretation_prompts,
    build_scale_mapping_prompts,
)
from src.schemas.analysis import AnalysisPipelineConfig
from src.schemas.cleaning import VariableMapping
from src.schemas.results import ParsedAnalysisBundle

T = TypeVar("T", bound=BaseModel)

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
_FLOAT_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+\.\d+(?![A-Za-z0-9_])")


def _strip_json_fences(raw_text: str) -> str:
    m = _JSON_FENCE_RE.search(raw_text)
    if m:
        return m.group(1).strip()
    return raw_text.strip()


def _collect_json_numbers(obj: Any, out: set[str]) -> None:
    """收集确定性结果 JSON 中出现的所有浮点数表达（含 2/3/4 位四舍五入形式）。"""
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        val = float(obj)
        out.add(f"{val:.2f}")
        out.add(f"{val:.3f}")
        out.add(f"{val:.4f}")
        out.add(str(val))
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_json_numbers(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_json_numbers(v, out)


def audit_narrative_numbers(
    text: str,
    bundle: ParsedAnalysisBundle,
    allowed_thresholds: tuple[str, ...] = ("0.05", "0.01", "0.001", "0.0001", "95.0"),
) -> list[str]:
    """核查 LLM 生成文本中的小数是否均可在确定性结果 JSON 中找到对应依据。"""
    known: set[str] = set(allowed_thresholds)
    _collect_json_numbers(bundle.model_dump(mode="json"), known)

    unmatched: list[str] = []
    for tok in _FLOAT_TOKEN_RE.findall(text):
        try:
            fval = float(tok)
        except ValueError:
            continue
        candidates = {tok, f"{fval:.2f}", f"{fval:.3f}", f"{fval:.4f}", str(fval)}
        if not (candidates & known):
            unmatched.append(tok)
    return unmatched


class LLMClient:
    """兼容 OpenAI 协议的大模型客户端封装。"""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        retry_policy: str = "default",
        client: Optional[Any] = None,
    ) -> None:
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        self.retry_policy = retry_policy
        if client is not None:
            self._client = client
        else:
            if not api_key:
                raise ValueError("未配置 LLM_API_KEY，请在模型设置中填写 API 密钥或配置对应环境变量。")
            max_http_retries = 0 if retry_policy == "none" else (4 if retry_policy == "aggressive" else 2)
            self._client = OpenAI(api_key=api_key, base_url=base_url, max_retries=max_http_retries)

    @classmethod
    def from_config(cls, config: AppConfig) -> "LLMClient":
        return cls(
            api_key=config.llm_api_key,
            base_url=config.llm_base_url,
            model=config.llm_model,
            retry_policy=config.llm_retry_policy,
        )

    def chat_text(self, system_prompt: str, user_prompt: str, temperature: float = 0.2) -> str:
        resp = self._client.chat.completions.create(
            model=self.model,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = resp.choices[0].message.content
        return (content or "").strip()

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        max_retries: int = 2,
        temperature: float = 0.1,
    ) -> T:
        """调用大模型并强制校验为目标 Pydantic 模型，失败时携带错误信息自动重试。"""
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        last_err: Optional[Exception] = None

        for _ in range(max_retries + 1):
            resp = self._client.chat.completions.create(
                model=self.model,
                temperature=temperature,
                messages=messages,
            )
            raw = (resp.choices[0].message.content or "").strip()
            cleaned = _strip_json_fences(raw)
            try:
                data = json.loads(cleaned)
                return response_model.model_validate(data)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_err = exc
                messages.append({"role": "assistant", "content": raw})
                messages.append(
                    {
                        "role": "user",
                        "content": f"上一次输出未通过 JSON/Schema 校验，错误如下：{exc}。请仅返回修正后的纯 JSON。",
                    }
                )

        raise ValueError(f"LLM 输出在 {max_retries + 1} 次尝试后仍未通过 Schema 校验: {last_err}")

    def parse_scale_structure(
        self,
        mappings: list[VariableMapping],
        scale_description: str,
    ) -> ScaleStructureSuggestion:
        sys_p, usr_p = build_scale_mapping_prompts(mappings, scale_description)
        return self.chat_json(sys_p, usr_p, ScaleStructureSuggestion)

    def plan_analysis_from_nl(
        self,
        available_variables: list[dict[str, str]],
        research_request: str,
    ) -> AnalysisPipelineConfig:
        sys_p, usr_p = build_analysis_plan_prompts(available_variables, research_request)
        return self.chat_json(sys_p, usr_p, AnalysisPipelineConfig)

    def generate_result_interpretation(
        self,
        bundle: ParsedAnalysisBundle,
        var_labels: Optional[dict[str, str]] = None,
    ) -> DualPerspectiveInterpretation:
        sys_p, usr_p = build_interpretation_prompts(bundle, var_labels)
        return self.chat_json(sys_p, usr_p, DualPerspectiveInterpretation, temperature=0.2)
