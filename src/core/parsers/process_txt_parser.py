"""Hayes PROCESS v3/v4 纯文本解析器与确定性中介效应判定引擎。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional, Union

from src.schemas.results import (
    IndirectEffectResult,
    MediationConclusion,
    MediationResult,
    PathCoefficient,
)


class ProcessParseError(ValueError):
    """PROCESS 纯文本输出解析失败或检测到 PROCESS 报错。"""


_CONCLUSION_LABELS_ZH: dict[MediationConclusion, str] = {
    MediationConclusion.NOT_SIGNIFICANT: "中介效应不显著",
    MediationConclusion.FULL_MEDIATION: "完全中介效应",
    MediationConclusion.PARTIAL_MEDIATION: "部分中介效应",
    MediationConclusion.SUPPRESSION_EFFECT: "遮掩效应（抑制效应）",
}

# 支持标准数字与省略前导零的小数（如 .0000 / -.1234 / 1.23e-04）
_NUM_PATTERN = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"

_HEADER_MODEL_RE = re.compile(r"Model\s*:\s*(\d+)")
_HEADER_Y_RE = re.compile(r"^\s*Y\s*:\s*(\S+)", re.MULTILINE)
_HEADER_X_RE = re.compile(r"^\s*X\s*:\s*(\S+)", re.MULTILINE)
_HEADER_M_RE = re.compile(r"^\s*M\d*\s*:\s*(\S+)", re.MULTILINE)
_SAMPLE_SIZE_RE = re.compile(r"Sample\s+Size\s*:\s*(\d+)")
_BOOT_SAMPLES_RE = re.compile(
    r"Number\s+of\s+bootstrap\s+samples\s+for\s+percentile\s+bootstrap\s+confidence\s+intervals\s*:\s*(\d+)",
    re.IGNORECASE,
)

_OUTCOME_SPLIT_RE = re.compile(r"OUTCOME\s+VARIABLE\s*:\s*(\S+)")

_COEFF_ROW_RE = re.compile(
    rf"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s*$",
    re.MULTILINE,
)

_TOTAL_EFFECT_RE = re.compile(
    rf"Total\s+effect\s+of\s+X\s+on\s+Y.*?^\s*({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})",
    re.DOTALL | re.MULTILINE | re.IGNORECASE,
)
_DIRECT_EFFECT_RE = re.compile(
    rf"Direct\s+effect\s+of\s+X\s+on\s+Y.*?^\s*({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})",
    re.DOTALL | re.MULTILINE | re.IGNORECASE,
)
_INDIRECT_SECTION_RE = re.compile(
    r"^\s*Indirect\s+effect\(s\)\s+of\s+X\s+on\s+Y\s*:(.*?)(?:^\s*(?:Completely\s+standardized|Partially\s+standardized|Ratio\s+of|Normal\s+theory)|\*{5,}|\Z)",
    re.DOTALL | re.MULTILINE | re.IGNORECASE,
)
_INDIRECT_ROW_RE = re.compile(
    rf"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s+({_NUM_PATTERN})\s*$",
    re.MULTILINE,
)


def determine_mediation_conclusion(
    indirect_effect: float,
    boot_llci: float,
    boot_ulci: float,
    c_total: float,
    c_prime: float,
    c_prime_p: float,
    alpha: float = 0.05,
) -> tuple[MediationConclusion, Optional[float], Optional[float], Optional[str]]:
    """确定性中介效应判定引擎（严禁交由 LLM 计算）。

    返回: (conclusion, effect_ratio_pct, suppression_ratio_pct, warning_note)
    """
    ci_contains_zero = boot_llci <= 0.0 <= boot_ulci
    if ci_contains_zero:
        return (
            MediationConclusion.NOT_SIGNIFICANT,
            None,
            None,
            "Bootstrap 95% 置信区间包含 0，中介路径不显著。",
        )

    if c_prime_p >= alpha:
        return (
            MediationConclusion.FULL_MEDIATION,
            100.0,
            None,
            None,
        )

    # 直接效应 c' 显著，比较间接效应 a*b 与直接效应 c' 符号
    if (indirect_effect * c_prime) > 0:
        ratio = round((indirect_effect / c_total) * 100.0, 2) if abs(c_total) > 1e-12 else None
        return (
            MediationConclusion.PARTIAL_MEDIATION,
            ratio,
            None,
            None,
        )

    # a*b 与 c' 异号 -> 遮掩效应（抑制效应）
    supp_ratio = round(abs(indirect_effect / c_prime) * 100.0, 2) if abs(c_prime) > 1e-12 else None
    warning = (
        f"检测到遮掩效应（抑制效应）：间接效应 ({indirect_effect:.4f}) 与直接效应 ({c_prime:.4f}) 方向相反，"
        f"|ab / c'| = {supp_ratio:.2f}%，总效应可能被掩盖，请重点在论文中讨论该机制。"
        if supp_ratio is not None
        else "检测到遮掩效应（抑制效应）：间接效应与直接效应方向相反。"
    )
    return (
        MediationConclusion.SUPPRESSION_EFFECT,
        None,
        supp_ratio,
        warning,
    )


def _parse_outcome_blocks(text: str) -> dict[str, dict[str, tuple[float, float, float, float, float, float]]]:
    """解析每个 OUTCOME VARIABLE 段落中的 Model 回归系数表。"""
    blocks: dict[str, dict[str, tuple[float, float, float, float, float, float]]] = {}
    parts = _OUTCOME_SPLIT_RE.split(text)
    # parts: [header, outcome1, body1, outcome2, body2, ...]
    for i in range(1, len(parts) - 1, 2):
        outcome_var = parts[i].strip()
        body = parts[i + 1]
        # 截断到下一个大效应汇总段前，避免误匹配
        stop_idx = body.find("TOTAL, DIRECT, AND INDIRECT EFFECTS")
        if stop_idx != -1:
            body = body[:stop_idx]
        coeff_map: dict[str, tuple[float, float, float, float, float, float]] = {}
        for m in _COEFF_ROW_RE.finditer(body):
            pred = m.group(1).strip()
            vals = tuple(float(m.group(k)) for k in range(2, 8))
            coeff_map[pred] = vals  # (coeff, se, t, p, llci, ulci)
        if outcome_var not in blocks:
            blocks[outcome_var] = coeff_map
        else:
            blocks[outcome_var].update(coeff_map)
    return blocks


def _parse_single_process_block(block_text: str) -> MediationResult:
    """解析单个 PROCESS Model 输出文本块。"""
    if "ERROR:" in block_text.upper() and "TOTAL, DIRECT, AND INDIRECT" not in block_text.upper():
        raise ProcessParseError("检测到 PROCESS 宏运行错误输出，无法解析效应值")

    model_m = _HEADER_MODEL_RE.search(block_text)
    y_m = _HEADER_Y_RE.search(block_text)
    x_m = _HEADER_X_RE.search(block_text)
    m_vars = [m.group(1).strip() for m in _HEADER_M_RE.finditer(block_text)]

    if not y_m or not x_m or not m_vars:
        raise ProcessParseError("未能从 PROCESS 输出中识别 Y / X / M 变量定义")

    model_num = int(model_m.group(1)) if model_m else 4
    y_var = y_m.group(1).strip()
    x_var = x_m.group(1).strip()

    n_m = _SAMPLE_SIZE_RE.search(block_text)
    sample_size = int(n_m.group(1)) if n_m else None

    boot_m = _BOOT_SAMPLES_RE.search(block_text)
    boot_samples = int(boot_m.group(1)) if boot_m else 5000

    outcome_blocks = _parse_outcome_blocks(block_text)

    total_m = _TOTAL_EFFECT_RE.search(block_text)
    direct_m = _DIRECT_EFFECT_RE.search(block_text)
    indirect_sec = _INDIRECT_SECTION_RE.search(block_text)

    if not direct_m or not indirect_sec:
        raise ProcessParseError("未能从 PROCESS 输出中提取 Direct effect 或 Indirect effect(s)")

    c_prime = float(direct_m.group(1))
    c_prime_se = float(direct_m.group(2))
    c_prime_t = float(direct_m.group(3))
    c_prime_p = float(direct_m.group(4))

    if total_m:
        c_total = float(total_m.group(1))
        c_se = float(total_m.group(2))
        c_t = float(total_m.group(3))
        c_p = float(total_m.group(4))
    else:
        c_total = c_prime
        c_se = None
        c_t = None
        c_p = None

    indirect_rows: dict[str, tuple[float, float, float, float]] = {}
    for row_m in _INDIRECT_ROW_RE.finditer(indirect_sec.group(1)):
        label = row_m.group(1).strip()
        indirect_rows[label] = (
            float(row_m.group(2)),
            float(row_m.group(3)),
            float(row_m.group(4)),
            float(row_m.group(5)),
        )

    if not indirect_rows:
        raise ProcessParseError("Indirect effect(s) 表中未解析到任何有效 Bootstrap 行")

    paths: list[PathCoefficient] = []
    indirect_effects: list[IndirectEffectResult] = []

    y_block = outcome_blocks.get(y_var, {})
    for idx, m_var in enumerate(m_vars):
        m_block = outcome_blocks.get(m_var, {})
        a_stats = m_block.get(x_var)
        b_stats = y_block.get(m_var)

        if a_stats:
            paths.append(
                PathCoefficient(
                    name=f"a_{idx + 1}" if len(m_vars) > 1 else "a",
                    from_var=x_var,
                    to_var=m_var,
                    effect=a_stats[0],
                    se=a_stats[1],
                    t=a_stats[2],
                    p_value=a_stats[3],
                    llci=a_stats[4],
                    ulci=a_stats[5],
                )
            )
        if b_stats:
            paths.append(
                PathCoefficient(
                    name=f"b_{idx + 1}" if len(m_vars) > 1 else "b",
                    from_var=m_var,
                    to_var=y_var,
                    effect=b_stats[0],
                    se=b_stats[1],
                    t=b_stats[2],
                    p_value=b_stats[3],
                    llci=b_stats[4],
                    ulci=b_stats[5],
                )
            )

        ind_tuple = indirect_rows.get(m_var)
        if ind_tuple is not None:
            ind_eff, b_se, b_llci, b_ulci = ind_tuple
            conc, eff_pct, supp_pct, warn = determine_mediation_conclusion(
                indirect_effect=ind_eff,
                boot_llci=b_llci,
                boot_ulci=b_ulci,
                c_total=c_total,
                c_prime=c_prime,
                c_prime_p=c_prime_p,
            )
            indirect_effects.append(
                IndirectEffectResult(
                    mediator=m_var,
                    effect=ind_eff,
                    boot_se=b_se,
                    boot_llci=b_llci,
                    boot_ulci=b_ulci,
                    conclusion=conc,
                    effect_ratio_pct=eff_pct,
                    suppression_ratio_pct=supp_pct,
                    conclusion_label_zh=_CONCLUSION_LABELS_ZH[conc],
                    warning_note=warn,
                )
            )

    paths.append(
        PathCoefficient(
            name="c_prime",
            from_var=x_var,
            to_var=y_var,
            effect=c_prime,
            se=c_prime_se,
            t=c_prime_t,
            p_value=c_prime_p,
        )
    )
    paths.append(
        PathCoefficient(
            name="c",
            from_var=x_var,
            to_var=y_var,
            effect=c_total,
            se=c_se,
            t=c_t,
            p_value=c_p,
        )
    )

    # 主间接效应优先取 TOTAL（多中介），否则取首个中介变量行
    primary_key = "TOTAL" if "TOTAL" in indirect_rows else m_vars[0]
    if primary_key not in indirect_rows:
        primary_key = next(iter(indirect_rows.keys()))
    primary_ind, primary_bse, primary_llci, primary_ulci = indirect_rows[primary_key]

    conclusion, eff_ratio, supp_ratio, warning_note = determine_mediation_conclusion(
        indirect_effect=primary_ind,
        boot_llci=primary_llci,
        boot_ulci=primary_ulci,
        c_total=c_total,
        c_prime=c_prime,
        c_prime_p=c_prime_p,
    )

    first_m = m_vars[0]
    a_first = outcome_blocks.get(first_m, {}).get(x_var)
    b_first = y_block.get(first_m)

    if a_first is None or b_first is None:
        raise ProcessParseError(f"未能从 OUTCOME VARIABLE 回归表中提取路径 a ({x_var}->{first_m}) 或 b ({first_m}->{y_var})")

    return MediationResult(
        model_number=model_num,
        x=x_var,
        y=y_var,
        mediators=m_vars,
        sample_size=sample_size,
        bootstrap_samples=boot_samples,
        a=a_first[0],
        a_se=a_first[1],
        a_t=a_first[2],
        a_p=a_first[3],
        b=b_first[0],
        b_se=b_first[1],
        b_t=b_first[2],
        b_p=b_first[3],
        c=c_total,
        c_se=c_se,
        c_t=c_t,
        c_p=c_p,
        c_prime=c_prime,
        c_prime_se=c_prime_se,
        c_prime_t=c_prime_t,
        c_prime_p=c_prime_p,
        indirect_effect=primary_ind,
        boot_se=primary_bse,
        boot_llci=primary_llci,
        boot_ulci=primary_ulci,
        conclusion=conclusion,
        effect_ratio_pct=eff_ratio,
        suppression_ratio_pct=supp_ratio,
        conclusion_label_zh=_CONCLUSION_LABELS_ZH[conclusion],
        warning_note=warning_note,
        paths=paths,
        indirect_effects=indirect_effects,
    )


def parse_process_txt(text: str) -> list[MediationResult]:
    """解析 Hayes PROCESS 纯文本输出（支持单个或多个连续 PROCESS 输出块）。"""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.strip():
        raise ProcessParseError("PROCESS 输出文本为空")

    # 按 "Run MATRIX procedure:" 拆分多个连续分析
    chunks = re.split(r"(?=Run\s+MATRIX\s+procedure\s*:)", normalized, flags=re.IGNORECASE)
    valid_chunks = [c for c in chunks if "OUTCOME VARIABLE" in c or "TOTAL, DIRECT, AND INDIRECT" in c]
    if not valid_chunks:
        valid_chunks = [normalized]

    return [_parse_single_process_block(chunk) for chunk in valid_chunks]


def parse_process_txt_file(file_path: Union[str, Path]) -> list[MediationResult]:
    """从本地 PROCESS TXT 文件读取并解析中介效应结果。"""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"PROCESS TXT 文件不存在: {path}")
    return parse_process_txt(path.read_text(encoding="utf-8", errors="replace"))
