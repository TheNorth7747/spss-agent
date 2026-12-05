"""SPSS OMS XML 透视表解析器（命名空间无关 XPath，兼容带/不带默认命名空间）。"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Optional, Union

from lxml import etree

from src.schemas.results import (
    CorrelationCell,
    CorrelationMatrixResult,
    DescriptiveRow,
    DescriptivesResult,
    DifferenceTestResult,
    FrequencyRow,
    FrequencyTableResult,
    GroupStat,
    ParsedAnalysisBundle,
    RegressionModelResult,
    RegressionPredictorResult,
)


def _to_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    text = str(val).strip()
    if not text or text in {".", "-", "N/A", "NaN"}:
        return None
    # 处理部分 SPSS 输出如 .000 或 <.001
    if text.startswith("<"):
        text = text[1:].strip()
    try:
        return float(text)
    except ValueError:
        return None


def _to_int(val: Any) -> Optional[int]:
    f = _to_float(val)
    if f is None or math.isnan(f):
        return None
    return int(round(f))


def _cell_value(cell: etree._Element) -> Optional[str]:
    """提取 OMS XML cell 节点中的数值或文本。"""
    num = cell.get("number")
    if num is not None and num.strip() != "":
        return num.strip()
    txt = cell.get("text")
    if txt is not None and txt.strip() != "":
        return txt.strip()
    content = "".join(cell.itertext()).strip()
    return content or None


def _extract_dimension_headers(dim_elem: etree._Element) -> list[str]:
    """递归提取列维度（或行维度）叶子类别名称。"""
    # 若存在直接子 category，递归展开叶子节点
    headers: list[str] = []

    def _walk(node: etree._Element) -> None:
        child_cats = node.xpath("./*[local-name()='category']")
        if not child_cats:
            text = node.get("text") or node.get("label") or ""
            if text:
                headers.append(text.strip())
            return
        for cat in child_cats:
            sub_cats = cat.xpath("./*[local-name()='category']")
            if sub_cats:
                _walk(cat)
            else:
                lbl = cat.get("text") or cat.get("label") or ""
                headers.append(lbl.strip())

    _walk(dim_elem)
    return headers


def _extract_table_rows(
    pivot: etree._Element,
) -> tuple[list[str], list[tuple[list[str], list[Optional[str]]]]]:
    """将 OMS pivotTable 展开为 (列标题列表, [(行路径标签列表, 单元格值列表), ...])。"""
    col_dims = pivot.xpath(".//*[local-name()='dimension' and @axis='column']")
    col_headers: list[str] = []
    if col_dims:
        col_headers = _extract_dimension_headers(col_dims[0])

    rows_out: list[tuple[list[str], list[Optional[str]]]] = []
    row_dims = pivot.xpath(".//*[local-name()='dimension' and @axis='row']")

    def _walk_row(node: etree._Element, prefix: list[str]) -> None:
        child_cats = node.xpath("./*[local-name()='category']")
        if child_cats:
            for cat in child_cats:
                lbl = (cat.get("text") or cat.get("label") or "").strip()
                _walk_row(cat, prefix + ([lbl] if lbl else []))
            return
        # 叶子节点：直接提取 cells
        cells = node.xpath("./*[local-name()='cell']")
        if cells:
            vals = [_cell_value(c) for c in cells]
            rows_out.append((prefix, vals))

    if row_dims:
        _walk_row(row_dims[0], [])

    return col_headers, rows_out


def _map_row_dict(col_headers: list[str], vals: list[Optional[str]]) -> dict[str, Optional[str]]:
    mapped: dict[str, Optional[str]] = {}
    for idx, v in enumerate(vals):
        key = col_headers[idx] if idx < len(col_headers) else f"col_{idx}"
        mapped[key] = v
    return mapped


def _extract_column_dict(col_dim: etree._Element) -> dict[str, Optional[str]]:
    """递归展开 SPSS OXML 行内 <dimension axis="column"> 的统计量键值映射。"""
    out: dict[str, Optional[str]] = {}

    def _walk(node: etree._Element, group_stack: list[str]) -> None:
        for child in node:
            tag = child.tag.split("}")[-1] if isinstance(child.tag, str) else ""
            if tag == "group":
                g_lbl = (child.get("text") or child.get("label") or "").strip()
                _walk(child, group_stack + ([g_lbl] if g_lbl else []))
            elif tag == "category":
                c_lbl = (
                    child.get("text") or child.get("label") or child.get("varName") or ""
                ).strip()
                cells = child.xpath("./*[local-name()='cell']")
                if cells:
                    val = _cell_value(cells[0])
                    if c_lbl and c_lbl not in out:
                        out[c_lbl] = val
                    if group_stack and c_lbl:
                        prefixed = f"{'::'.join(group_stack)}::{c_lbl}"
                        out[prefixed] = val
                _walk(child, group_stack)

    _walk(col_dim, [])
    return out


def _extract_table_row_dicts(
    pivot: etree._Element,
) -> list[tuple[list[str], dict[str, Optional[str]]]]:
    """统一提取行路径与行单元格字典，同时兼容真实 SPSS OXML 嵌套结构与扁平测试 XML。"""
    has_inline_cols = bool(
        pivot.xpath(".//*[local-name()='dimension' and @axis='column']//*[local-name()='cell']")
    )
    if not has_inline_cols:
        col_headers, rows = _extract_table_rows(pivot)
        return [(path, _map_row_dict(col_headers, vals)) for path, vals in rows]

    rows_out: list[tuple[list[str], dict[str, Optional[str]]]] = []

    def _walk(node: etree._Element, row_path: list[str]) -> None:
        for child in node:
            tag = child.tag.split("}")[-1] if isinstance(child.tag, str) else ""
            if tag == "dimension":
                axis = (child.get("axis") or "").lower()
                if axis in {"layer", "row"}:
                    _walk(child, row_path)
            elif tag == "group":
                _walk(child, row_path)
            elif tag == "category":
                lbl = (
                    child.get("text") or child.get("label") or child.get("varName") or ""
                ).strip()
                next_path = row_path + ([lbl] if lbl else [])
                col_dims = child.xpath("./*[local-name()='dimension' and @axis='column']")
                if col_dims:
                    rd = _extract_column_dict(col_dims[0])
                    if rd:
                        rows_out.append((next_path, rd))
                else:
                    _walk(child, next_path)

    _walk(pivot, [])
    return rows_out


_DEP_FOOTNOTE_RE = re.compile(r"(?:因变量|Dependent Variable)\s*[：:]\s*(.+)", re.IGNORECASE)


def _extract_dependent_from_footnotes(pivot: etree._Element) -> Optional[str]:
    """从 OXML footnote 中提取因变量名称（如 '因变量：心理健康'）。"""
    for note in pivot.xpath(".//*[local-name()='footnote']//*[local-name()='note']"):
        txt = (note.get("text") or "".join(note.itertext()) or "").strip()
        m = _DEP_FOOTNOTE_RE.search(txt)
        if m:
            return m.group(1).strip()
    return None


def _find_col(row_dict: dict[str, Optional[str]], candidates: tuple[str, ...]) -> Optional[str]:
    lower_map = {k.lower(): v for k, v in row_dict.items()}
    for cand in candidates:
        cl = cand.lower()
        if cl in lower_map and lower_map[cl] is not None:
            return lower_map[cl]
    for cand in candidates:
        cl = cand.lower()
        if len(cl) < 3:
            continue
        for k, v in lower_map.items():
            if cl in k and v is not None:
                return v
    return None


def _compute_cohens_d_independent(g1: GroupStat, g2: GroupStat) -> Optional[float]:
    if g1.n < 2 or g2.n < 2:
        return None
    pooled_var = (
        ((g1.n - 1) * (g1.sd ** 2) + (g2.n - 1) * (g2.sd ** 2))
        / (g1.n + g2.n - 2)
    )
    if pooled_var <= 0:
        return None
    return round((g1.mean - g2.mean) / math.sqrt(pooled_var), 4)


def _parse_frequencies(pivots: list[etree._Element]) -> list[FrequencyTableResult]:
    results: list[FrequencyTableResult] = []
    for pt in pivots:
        sub_type = (pt.get("subType") or "").lower()
        if "frequencies" not in sub_type and "frequency" not in sub_type:
            continue
        var_name = pt.get("varName") or pt.get("label") or pt.get("text") or "Unknown"
        rows = _extract_table_row_dicts(pt)
        freq_rows: list[FrequencyRow] = []
        total_n = 0
        for path, rd in rows:
            cat_label = path[-1] if path else ""
            if not cat_label or cat_label.lower() in {"total", "总计", "valid", "missing", "缺失", "有效"}:
                if cat_label.lower() in {"total", "总计"}:
                    cnt = _to_int(_find_col(rd, ("Frequency", "频率", "频数", "N")))
                    if cnt is not None:
                        total_n = cnt
                continue
            cnt = _to_int(_find_col(rd, ("Frequency", "频率", "频数", "N")))
            pct = _to_float(_find_col(rd, ("Percent", "百分比")))
            vpct = _to_float(_find_col(rd, ("Valid Percent", "有效百分比")))
            if cnt is not None:
                freq_rows.append(
                    FrequencyRow(
                        category=cat_label,
                        count=cnt,
                        percent=pct if pct is not None else 0.0,
                        valid_percent=vpct,
                    )
                )
        if freq_rows:
            if total_n == 0:
                total_n = sum(r.count for r in freq_rows)
            results.append(
                FrequencyTableResult(
                    variable=var_name,
                    label=pt.get("label") or var_name,
                    rows=freq_rows,
                    total_n=total_n,
                )
            )
    return results


def _parse_descriptives(pivots: list[etree._Element]) -> list[DescriptiveRow]:
    results: list[DescriptiveRow] = []
    for pt in pivots:
        sub_type = (pt.get("subType") or "").lower()
        if sub_type not in {"descriptive statistics", "descriptives"}:
            continue
        rows = _extract_table_row_dicts(pt)
        for path, rd in rows:
            if not path:
                continue
            var_name = path[-1]
            if var_name.lower() in {
                "valid n (listwise)",
                "有效个案数(成列)",
                "有效个案数（成列）",
            }:
                continue
            n = _to_int(_find_col(rd, ("N", "个案数")))
            mean = _to_float(_find_col(rd, ("Mean", "平均值", "均值")))
            sd = _to_float(_find_col(rd, ("Std. Deviation", "Std Deviation", "标准差")))
            if n is not None and mean is not None and sd is not None:
                results.append(
                    DescriptiveRow(
                        variable=var_name,
                        n=n,
                        min_val=_to_float(_find_col(rd, ("Minimum", "最小值"))),
                        max_val=_to_float(_find_col(rd, ("Maximum", "最大值"))),
                        mean=mean,
                        sd=sd,
                    )
                )
    return results


def _parse_ttest_commands(cmd_nodes: list[etree._Element]) -> list[DifferenceTestResult]:
    results: list[DifferenceTestResult] = []
    for cmd in cmd_nodes:
        pivots = cmd.xpath(".//*[local-name()='pivotTable']")
        group_stats_by_dep: dict[str, list[GroupStat]] = {}
        group_var: Optional[str] = None

        for pt in pivots:
            sub = (pt.get("subType") or "").lower()
            if "group statistics" in sub:
                group_var = pt.get("groupVar") or group_var
                if not group_var:
                    inner_dims = pt.xpath(".//*[local-name()='dimension' and @axis='row']")
                    for d in inner_dims[1:]:
                        gv = d.get("varName") or d.get("label") or d.get("text")
                        if gv:
                            group_var = gv
                            break
                rows = _extract_table_row_dicts(pt)
                for path, rd in rows:
                    if len(path) >= 2:
                        dep, grp = path[0], path[1]
                    elif len(path) == 1:
                        dep, grp = "Unknown", path[0]
                    else:
                        continue
                    n = _to_int(_find_col(rd, ("N", "个案数")))
                    mean = _to_float(_find_col(rd, ("Mean", "平均值", "均值")))
                    sd = _to_float(_find_col(rd, ("Std. Deviation", "标准差")))
                    if n is not None and mean is not None and sd is not None:
                        group_stats_by_dep.setdefault(dep, []).append(
                            GroupStat(group=grp, n=n, mean=mean, sd=sd)
                        )

        for pt in pivots:
            sub = (pt.get("subType") or "").lower()
            if "independent samples test" in sub:
                rows = _extract_table_row_dicts(pt)
                rows_by_dep: dict[str, list[tuple[str, dict[str, Optional[str]]]]] = {}
                for path, rd in rows:
                    dep = path[0] if path else "Unknown"
                    assumption = path[1] if len(path) > 1 else ""
                    rows_by_dep.setdefault(dep, []).append((assumption, rd))
                for dep, candidates in rows_by_dep.items():
                    eq_row = candidates[0][1]
                    neq_row = candidates[1][1] if len(candidates) > 1 else eq_row
                    levene_p = _to_float(
                        _find_col(eq_row, ("莱文方差等同性检验::显著性", "Levene Sig.", "Sig.", "显著性"))
                    )
                    # 若 Levene p < 0.05 选用方差不齐行，否则选用方差齐行
                    chosen = neq_row if (levene_p is not None and levene_p < 0.05) else eq_row
                    t_val = _to_float(_find_col(chosen, ("平均值等同性 t 检验::t", "t")))
                    df_val = _to_float(_find_col(chosen, ("平均值等同性 t 检验::自由度", "df", "自由度")))
                    p_val = _to_float(
                        _find_col(
                            chosen,
                            (
                                "平均值等同性 t 检验::显著性 （双尾）",
                                "平均值等同性 t 检验::显著性（双尾）",
                                "Two-Sided p",
                                "Sig. (2-tailed)",
                                "Sig (2-tailed)",
                                "显著性 （双尾）",
                                "显著性（双尾）",
                                "p",
                            ),
                        )
                    )
                    md = _to_float(
                        _find_col(chosen, ("平均值等同性 t 检验::平均值差值", "Mean Difference", "平均值差值", "均值差"))
                    )
                    gstats = group_stats_by_dep.get(dep, [])
                    d_val = (
                        _compute_cohens_d_independent(gstats[0], gstats[1])
                        if len(gstats) >= 2
                        else None
                    )
                    if t_val is not None and p_val is not None:
                        results.append(
                            DifferenceTestResult(
                                test_type="independent_t",
                                dependent_var=dep,
                                group_var=group_var,
                                group_stats=gstats,
                                statistic_name="t",
                                statistic=t_val,
                                df=df_val,
                                p_value=p_val,
                                effect_size=d_val,
                                effect_size_name="Cohen's d" if d_val is not None else None,
                                mean_diff=md,
                            )
                        )
            elif "paired samples test" in sub:
                rows = _extract_table_row_dicts(pt)
                for path, rd in rows:
                    pair_name = path[-1] if path else "Pair"
                    t_val = _to_float(_find_col(rd, ("t",)))
                    df_val = _to_float(_find_col(rd, ("df", "自由度")))
                    p_val = _to_float(
                        _find_col(rd, ("Two-Sided p", "Sig. (2-tailed)", "显著性 （双尾）", "显著性（双尾）", "p"))
                    )
                    md = _to_float(_find_col(rd, ("Mean Difference", "Mean", "平均值差值", "平均值", "均值差")))
                    sd_diff = _to_float(_find_col(rd, ("Std. Deviation", "标准差")))
                    d_val = (
                        round(md / sd_diff, 4)
                        if (md is not None and sd_diff and sd_diff > 0)
                        else None
                    )
                    if t_val is not None and p_val is not None:
                        results.append(
                            DifferenceTestResult(
                                test_type="paired_t",
                                dependent_var=pair_name,
                                statistic_name="t",
                                statistic=t_val,
                                df=df_val,
                                p_value=p_val,
                                effect_size=d_val,
                                effect_size_name="Cohen's d" if d_val is not None else None,
                                mean_diff=md,
                            )
                        )
    return results


def _parse_oneway_commands(cmd_nodes: list[etree._Element]) -> list[DifferenceTestResult]:
    results: list[DifferenceTestResult] = []
    for cmd in cmd_nodes:
        pivots = cmd.xpath(".//*[local-name()='pivotTable']")
        desc_by_dep: dict[str, list[GroupStat]] = {}
        for pt in pivots:
            sub = (pt.get("subType") or "").lower()
            if sub == "descriptives":
                rows = _extract_table_row_dicts(pt)
                for path, rd in rows:
                    if len(path) >= 2:
                        dep, grp = path[0], path[1]
                    elif len(path) == 1:
                        dep, grp = "Unknown", path[0]
                    else:
                        continue
                    if grp.lower() in {"total", "总计"}:
                        continue
                    n = _to_int(_find_col(rd, ("N", "个案数")))
                    mean = _to_float(_find_col(rd, ("Mean", "平均值", "均值")))
                    sd = _to_float(_find_col(rd, ("Std. Deviation", "标准差")))
                    if n is not None and mean is not None and sd is not None:
                        desc_by_dep.setdefault(dep, []).append(
                            GroupStat(group=grp, n=n, mean=mean, sd=sd)
                        )

        for pt in pivots:
            sub = (pt.get("subType") or "").lower()
            if sub == "anova":
                rows = _extract_table_row_dicts(pt)
                by_dep: dict[str, dict[str, dict[str, Optional[str]]]] = {}
                for path, rd in rows:
                    if len(path) >= 2:
                        dep, src = path[0], path[1]
                    elif len(path) == 1:
                        dep, src = "Unknown", path[0]
                    else:
                        continue
                    by_dep.setdefault(dep, {})[src] = rd
                for dep, src_map in by_dep.items():
                    between = None
                    within = None
                    total_row = None
                    for k, v in src_map.items():
                        kl = k.lower()
                        if "between" in kl or "组间" in kl:
                            between = v
                        elif "within" in kl or "组内" in kl:
                            within = v
                        elif "total" in kl or "总计" in kl:
                            total_row = v
                    if between is None:
                        continue
                    f_val = _to_float(_find_col(between, ("F",)))
                    p_val = _to_float(_find_col(between, ("Sig.", "显著性", "p")))
                    df_b = _to_float(_find_col(between, ("df", "自由度")))
                    df_w = _to_float(_find_col(within, ("df", "自由度"))) if within else None
                    ss_b = _to_float(_find_col(between, ("Sum of Squares", "平方和")))
                    ss_t = (
                        _to_float(_find_col(total_row, ("Sum of Squares", "平方和")))
                        if total_row
                        else None
                    )
                    eta2 = (
                        round(ss_b / ss_t, 4)
                        if (ss_b is not None and ss_t and ss_t > 0)
                        else None
                    )
                    if f_val is not None and p_val is not None:
                        results.append(
                            DifferenceTestResult(
                                test_type="oneway_anova",
                                dependent_var=dep,
                                group_stats=desc_by_dep.get(dep, []),
                                statistic_name="F",
                                statistic=f_val,
                                df_between=df_b,
                                df_within=df_w,
                                p_value=p_val,
                                effect_size=eta2,
                                effect_size_name="η²" if eta2 is not None else None,
                            )
                        )
    return results


def _parse_unianova_commands(cmd_nodes: list[etree._Element]) -> list[DifferenceTestResult]:
    results: list[DifferenceTestResult] = []
    for cmd in cmd_nodes:
        pivots = cmd.xpath(".//*[local-name()='pivotTable']")
        desc_stats: list[GroupStat] = []
        dep_name = cmd.get("dependentVar") or "Dependent"
        group_var = cmd.get("groupVar")

        for pt in pivots:
            sub = (pt.get("subType") or "").lower()
            if "descriptive" in sub:
                rows = _extract_table_row_dicts(pt)
                for path, rd in rows:
                    grp = path[-1] if path else ""
                    if not grp or grp.lower() in {"total", "总计"}:
                        continue
                    n = _to_int(_find_col(rd, ("N", "个案数")))
                    mean = _to_float(_find_col(rd, ("Mean", "平均值", "均值")))
                    sd = _to_float(_find_col(rd, ("Std. Deviation", "标准差")))
                    if n is not None and mean is not None and sd is not None:
                        desc_stats.append(GroupStat(group=grp, n=n, mean=mean, sd=sd))

        for pt in pivots:
            sub = (pt.get("subType") or "").lower()
            if "tests of between-subjects effects" in sub:
                dep_name = pt.get("dependentVar") or _extract_dependent_from_footnotes(pt) or dep_name
                rows = _extract_table_row_dicts(pt)
                err_df: Optional[float] = None
                target_row: Optional[tuple[str, dict[str, Optional[str]]]] = None
                for path, rd in rows:
                    src = path[-1] if path else ""
                    sl = src.lower()
                    if sl in {"error", "误差"}:
                        err_df = _to_float(_find_col(rd, ("df", "自由度")))
                    elif sl not in {
                        "corrected model",
                        "intercept",
                        "total",
                        "corrected total",
                        "修正模型",
                        "截距",
                        "总计",
                        "修正后总计",
                    }:
                        # 最后一个非协变量主效应行，或匹配 group_var
                        if group_var and src == group_var:
                            target_row = (src, rd)
                        elif target_row is None or "group" in sl or "cond" in sl or "班" in src:
                            target_row = (src, rd)

                if target_row is not None:
                    src_name, rd = target_row
                    f_val = _to_float(_find_col(rd, ("F",)))
                    p_val = _to_float(_find_col(rd, ("Sig.", "显著性", "p")))
                    df_b = _to_float(_find_col(rd, ("df", "自由度")))
                    eta_p2 = _to_float(_find_col(rd, ("Partial Eta Squared", "偏 Eta 方", "偏 Eta 平方")))
                    if f_val is not None and p_val is not None:
                        results.append(
                            DifferenceTestResult(
                                test_type="ancova",
                                dependent_var=dep_name,
                                group_var=group_var or src_name,
                                group_stats=desc_stats,
                                statistic_name="F",
                                statistic=f_val,
                                df_between=df_b,
                                df_within=err_df,
                                p_value=p_val,
                                effect_size=eta_p2,
                                effect_size_name="偏 η²" if eta_p2 is not None else None,
                            )
                        )
    return results


def _parse_correlations(cmd_nodes: list[etree._Element]) -> list[CorrelationMatrixResult]:
    results: list[CorrelationMatrixResult] = []
    for cmd in cmd_nodes:
        cmd_name = (cmd.get("command") or "").lower()
        method = "spearman" if "nonpar" in cmd_name else "pearson"
        pivots = cmd.xpath(".//*[local-name()='pivotTable']")

        means: dict[str, float] = {}
        sds: dict[str, float] = {}
        for pt in pivots:
            sub = (pt.get("subType") or "").lower()
            if "descriptive" in sub:
                rows = _extract_table_row_dicts(pt)
                for path, rd in rows:
                    if not path:
                        continue
                    var_name = path[-1]
                    m = _to_float(_find_col(rd, ("Mean", "平均值", "均值")))
                    s = _to_float(_find_col(rd, ("Std. Deviation", "标准差")))
                    if m is not None:
                        means[var_name] = m
                    if s is not None:
                        sds[var_name] = s

        for pt in pivots:
            sub = (pt.get("subType") or "").lower()
            if "correlations" not in sub:
                continue
            rows = _extract_table_row_dicts(pt)
            variables: list[str] = []
            matrix: dict[str, dict[str, float]] = {}
            p_matrix: dict[str, dict[str, Optional[float]]] = {}
            n_matrix: dict[str, dict[str, Optional[int]]] = {}

            for path, rd in rows:
                if len(path) < 2:
                    continue
                var_x, stat_kind = path[0], path[1].lower()
                if var_x not in variables:
                    variables.append(var_x)
                matrix.setdefault(var_x, {})
                p_matrix.setdefault(var_x, {})
                n_matrix.setdefault(var_x, {})

                for var_y, raw_val in rd.items():
                    if "::" in var_y:
                        continue
                    if "correlation" in stat_kind or "相关" in stat_kind or stat_kind == "r":
                        f_v = _to_float(raw_val)
                        if f_v is not None:
                            matrix[var_x][var_y] = f_v
                    elif "sig" in stat_kind or "显著" in stat_kind or stat_kind == "p":
                        p_matrix[var_x][var_y] = _to_float(raw_val)
                    elif stat_kind == "n" or "个案数" in stat_kind:
                        n_matrix[var_x][var_y] = _to_int(raw_val)

            cells: list[CorrelationCell] = []
            for i, vx in enumerate(variables):
                for j, vy in enumerate(variables):
                    if j <= i and vy in matrix.get(vx, {}):
                        cells.append(
                            CorrelationCell(
                                var_x=vx,
                                var_y=vy,
                                r=matrix[vx][vy],
                                p_value=p_matrix.get(vx, {}).get(vy),
                                n=n_matrix.get(vx, {}).get(vy),
                            )
                        )
            if variables:
                results.append(
                    CorrelationMatrixResult(
                        method=method,
                        variables=variables,
                        matrix=matrix,
                        p_matrix=p_matrix,
                        means=means,
                        sds=sds,
                        cells=cells,
                    )
                )
    return results


def _parse_regressions(cmd_nodes: list[etree._Element]) -> list[RegressionModelResult]:
    results: list[RegressionModelResult] = []
    for cmd in cmd_nodes:
        pivots = cmd.xpath(".//*[local-name()='pivotTable']")
        dep_var = cmd.get("dependentVar") or "Y"

        summary_by_model: dict[int, dict[str, Optional[float]]] = {}
        anova_by_model: dict[int, dict[str, Optional[float]]] = {}
        preds_by_model: dict[int, list[RegressionPredictorResult]] = {}

        for pt in pivots:
            sub = (pt.get("subType") or "").lower()
            dep_var = pt.get("dependentVar") or _extract_dependent_from_footnotes(pt) or dep_var
            rows = _extract_table_row_dicts(pt)

            if "model summary" in sub:
                for path, rd in rows:
                    m_idx = _to_int(path[0]) if path else 1
                    m_idx = m_idx or 1
                    summary_by_model[m_idx] = {
                        "r": _to_float(_find_col(rd, ("R",))),
                        "r2": _to_float(_find_col(rd, ("R Square", "R 方"))),
                        "adj_r2": _to_float(_find_col(rd, ("Adjusted R Square", "调整后 R 方"))),
                        "delta_r2": _to_float(
                            _find_col(rd, ("更改统计::R 方变化量", "R Square Change", "R 方变化量", "R 方更改"))
                        ),
                        "f_chg": _to_float(
                            _find_col(rd, ("更改统计::F 变化量", "F Change", "F 变化量", "F 更改"))
                        ),
                        "p_chg": _to_float(
                            _find_col(rd, ("更改统计::显著性 F 变化量", "Sig. F Change", "显著性 F 变化量", "显著性 F 更改"))
                        ),
                    }
            elif "anova" in sub:
                for path, rd in rows:
                    m_idx = _to_int(path[0]) if path else 1
                    m_idx = m_idx or 1
                    src = path[1].lower() if len(path) > 1 else ""
                    if "regression" in src or "回归" in src:
                        anova_by_model[m_idx] = {
                            "f": _to_float(_find_col(rd, ("F",))),
                            "p": _to_float(_find_col(rd, ("Sig.", "显著性", "p"))),
                        }
            elif "coefficients" in sub:
                for path, rd in rows:
                    m_idx = _to_int(path[0]) if path else 1
                    m_idx = m_idx or 1
                    pred_name = path[-1] if path else "Predictor"
                    b_val = _to_float(_find_col(rd, ("未标准化系数::B", "B")))
                    se_val = _to_float(
                        _find_col(rd, ("未标准化系数::标准错误", "Std. Error", "标准错误", "标准误差"))
                    )
                    beta_val = _to_float(_find_col(rd, ("标准化系数::Beta", "Beta")))
                    t_val = _to_float(_find_col(rd, ("t",)))
                    p_val = _to_float(_find_col(rd, ("Sig.", "显著性", "p")))
                    tol_val = _to_float(_find_col(rd, ("共线性统计::容差", "Tolerance", "容差")))
                    vif_val = _to_float(_find_col(rd, ("共线性统计::VIF", "VIF")))
                    if b_val is not None and se_val is not None and t_val is not None and p_val is not None:
                        preds_by_model.setdefault(m_idx, []).append(
                            RegressionPredictorResult(
                                predictor=pred_name,
                                b=b_val,
                                se=se_val,
                                beta=beta_val,
                                t=t_val,
                                p_value=p_val,
                                tolerance=tol_val,
                                vif=vif_val,
                            )
                        )

        all_indices = sorted(
            set(summary_by_model.keys()) | set(preds_by_model.keys())
        )
        for idx in all_indices:
            sm = summary_by_model.get(idx, {})
            av = anova_by_model.get(idx, {})
            results.append(
                RegressionModelResult(
                    model_index=idx,
                    dependent_var=dep_var,
                    r=sm.get("r"),
                    r_squared=sm.get("r2") if sm.get("r2") is not None else 0.0,
                    adj_r_squared=sm.get("adj_r2"),
                    delta_r_squared=sm.get("delta_r2"),
                    f_value=av.get("f") if av.get("f") is not None else sm.get("f_chg"),
                    f_p_value=av.get("p") if av.get("p") is not None else sm.get("p_chg"),
                    predictors=preds_by_model.get(idx, []),
                )
            )
    return results


def parse_oms_xml(xml_content: str | bytes) -> ParsedAnalysisBundle:
    """解析 SPSS OMS XML 内容并返回标准化 ParsedAnalysisBundle。"""
    if isinstance(xml_content, str):
        xml_bytes = xml_content.encode("utf-8")
    else:
        xml_bytes = xml_content

    root = etree.fromstring(xml_bytes)
    all_commands = root.xpath(".//*[local-name()='command']")

    freq_pivots: list[etree._Element] = []
    desc_pivots: list[etree._Element] = []
    ttest_cmds: list[etree._Element] = []
    oneway_cmds: list[etree._Element] = []
    unianova_cmds: list[etree._Element] = []
    corr_cmds: list[etree._Element] = []
    reg_cmds: list[etree._Element] = []

    for cmd in all_commands:
        cname = (cmd.get("command") or "").strip().lower()
        if "frequencies" in cname:
            freq_pivots.extend(cmd.xpath(".//*[local-name()='pivotTable']"))
        elif "descriptives" in cname:
            desc_pivots.extend(cmd.xpath(".//*[local-name()='pivotTable']"))
        elif "t-test" in cname:
            ttest_cmds.append(cmd)
        elif "oneway" in cname:
            oneway_cmds.append(cmd)
        elif "unianova" in cname:
            unianova_cmds.append(cmd)
        elif "correlations" in cname or "nonpar corr" in cname:
            corr_cmds.append(cmd)
        elif "regression" in cname:
            reg_cmds.append(cmd)

    freqs = _parse_frequencies(freq_pivots)
    descs = _parse_descriptives(desc_pivots)
    descriptives_res = (
        DescriptivesResult(frequencies=freqs, descriptives=descs)
        if (freqs or descs)
        else None
    )

    differences = (
        _parse_ttest_commands(ttest_cmds)
        + _parse_oneway_commands(oneway_cmds)
        + _parse_unianova_commands(unianova_cmds)
    )
    correlations = _parse_correlations(corr_cmds)
    regressions = _parse_regressions(reg_cmds)

    return ParsedAnalysisBundle(
        descriptives=descriptives_res,
        differences=differences,
        correlations=correlations,
        regressions=regressions,
    )


def parse_oms_xml_file(file_path: Union[str, Path]) -> ParsedAnalysisBundle:
    """从本地 OMS XML 文件读取并解析统计结果。"""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"OMS XML 文件不存在: {path}")
    return parse_oms_xml(path.read_bytes())
