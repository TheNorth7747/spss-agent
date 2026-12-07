"""Word 标准三线表生成器（python-docx + 底层 OOXML 边框精确控制）。

边框规范（中国教育心理学 / APA 期刊标准）：
- 顶线：1.5pt (w:sz="12")
- 栏目线（表头下边线）：0.75pt (w:sz="6")
- 底线：1.5pt (w:sz="12")
- 全部竖线与中间横线：none
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from docx.table import Table, _Cell

from src.schemas.results import (
    CorrelationMatrixResult,
    DescriptivesResult,
    DifferenceTestResult,
    MediationConclusion,
    MediationResult,
    ParsedAnalysisBundle,
    RegressionModelResult,
)

_CONCLUSION_ZH = {
    MediationConclusion.NOT_SIGNIFICANT: "中介效应不显著",
    MediationConclusion.FULL_MEDIATION: "完全中介效应",
    MediationConclusion.PARTIAL_MEDIATION: "部分中介效应",
    MediationConclusion.SUPPRESSION_EFFECT: "遮掩效应（抑制效应）",
}


def format_sig_stars(p_value: Optional[float]) -> str:
    """按心理学期刊规范生成显著性星号标注。"""
    if p_value is None:
        return ""
    if p_value < 0.001:
        return "***"
    if p_value < 0.01:
        return "**"
    if p_value < 0.05:
        return "*"
    return ""


def format_num(val: Optional[float], digits: int = 3) -> str:
    """格式化数值，缺失时返回 '-'。"""
    if val is None:
        return "-"
    return f"{val:.{digits}f}"


def _display_name(var: str, var_labels: Optional[dict[str, str]]) -> str:
    if var_labels and var in var_labels and var_labels[var]:
        return var_labels[var]
    return var


def _set_cell_borders(
    cell: _Cell,
    top: Optional[tuple[str, str]] = None,
    bottom: Optional[tuple[str, str]] = None,
    left: tuple[str, str] = ("none", "0"),
    right: tuple[str, str] = ("none", "0"),
) -> None:
    """清理并重写单元格 OOXML 边框。"""
    tc_pr = cell._tc.get_or_add_tcPr()
    for existing in tc_pr.findall(qn("w:tcBorders")):
        tc_pr.remove(existing)

    borders = OxmlElement("w:tcBorders")
    spec = {
        "top": top or ("none", "0"),
        "left": left,
        "bottom": bottom or ("none", "0"),
        "right": right,
    }
    for edge, (val, sz) in spec.items():
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), val)
        if val != "none":
            el.set(qn("w:sz"), sz)
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), "000000")
        borders.append(el)
    tc_pr.append(borders)


def apply_three_line_borders(table: Table) -> None:
    """为 python-docx 表格应用标准三线表 OOXML 边框与字体排版。"""
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl_pr = table._tbl.tblPr
    for existing in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(existing)

    tbl_borders = OxmlElement("w:tblBorders")
    tbl_spec = {
        "top": ("single", "12"),
        "bottom": ("single", "12"),
        "left": ("none", "0"),
        "right": ("none", "0"),
        "insideH": ("none", "0"),
        "insideV": ("none", "0"),
    }
    for edge, (val, sz) in tbl_spec.items():
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), val)
        if val != "none":
            el.set(qn("w:sz"), sz)
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), "000000")
        tbl_borders.append(el)
    tbl_pr.append(tbl_borders)

    n_rows = len(table.rows)
    for r_idx, row in enumerate(table.rows):
        is_header = r_idx == 0
        is_last = r_idx == n_rows - 1
        top_spec = ("single", "12") if is_header else ("none", "0")
        if is_header and is_last:
            bottom_spec = ("single", "12")
        elif is_header:
            bottom_spec = ("single", "6")
        elif is_last:
            bottom_spec = ("single", "12")
        else:
            bottom_spec = ("none", "0")

        for c_idx, cell in enumerate(row.cells):
            _set_cell_borders(
                cell,
                top=top_spec,
                bottom=bottom_spec,
                left=("none", "0"),
                right=("none", "0"),
            )
            for p in cell.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT if (not is_header and c_idx == 0) else WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                for run in p.runs:
                    run.font.name = "Times New Roman"
                    run._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
                    run.font.size = Pt(10.5)
                    if is_header:
                        run.bold = True


def _add_table_title(doc: Document, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(title)
    run.bold = True
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
    run.font.size = Pt(10.5)


def _add_table_note(doc: Document, note: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(8)
    run = p.add_run(note)
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    run.font.size = Pt(9)


def _populate_table(doc: Document, headers: list[str], rows: list[list[str]]) -> Table:
    table = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    for c_idx, h in enumerate(headers):
        table.cell(0, c_idx).text = h
    for r_idx, row_vals in enumerate(rows, start=1):
        for c_idx, val in enumerate(row_vals):
            table.cell(r_idx, c_idx).text = str(val)
    apply_three_line_borders(table)
    return table


def _add_descriptives_tables(
    doc: Document,
    desc: DescriptivesResult,
    var_labels: Optional[dict[str, str]],
    table_idx: int,
) -> int:
    if desc.frequencies:
        _add_table_title(doc, f"表 {table_idx} 样本人口学基本情况分布")
        rows: list[list[str]] = []
        for ft in desc.frequencies:
            v_lbl = _display_name(ft.variable, var_labels)
            for idx, fr in enumerate(ft.rows):
                rows.append(
                    [
                        v_lbl if idx == 0 else "",
                        fr.category,
                        str(fr.count),
                        f"{fr.percent:.2f}%",
                    ]
                )
        _populate_table(doc, ["变量", "类别", "人数 (N)", "百分比 (%)"], rows)
        _add_table_note(doc, "注：百分比为有效样本占比。")
        table_idx += 1

    if desc.descriptives:
        _add_table_title(doc, f"表 {table_idx} 核心连续变量描述性统计结果")
        rows = [
            [
                _display_name(d.variable, var_labels),
                str(d.n),
                format_num(d.min_val, 2),
                format_num(d.max_val, 2),
                format_num(d.mean, 3),
                format_num(d.sd, 3),
            ]
            for d in desc.descriptives
        ]
        _populate_table(doc, ["变量", "N", "最小值", "最大值", "均值 (M)", "标准差 (SD)"], rows)
        _add_table_note(doc, "注：M 为算术平均数，SD 为标准差。")
        table_idx += 1
    return table_idx


def _add_difference_tables(
    doc: Document,
    diffs: list[DifferenceTestResult],
    var_labels: Optional[dict[str, str]],
    table_idx: int,
) -> int:
    if not diffs:
        return table_idx
    _add_table_title(doc, f"表 {table_idx} 组间/前后测差异检验结果")
    rows: list[list[str]] = []
    for d in diffs:
        dep_lbl = _display_name(d.dependent_var, var_labels)
        grp_desc = "；".join(
            f"{g.group}: {g.mean:.2f}±{g.sd:.2f} (n={g.n})" for g in d.group_stats
        ) or "-"
        stat_str = f"{d.statistic_name} = {d.statistic:.3f}{format_sig_stars(d.p_value)}"
        eff_str = (
            f"{d.effect_size_name} = {d.effect_size:.3f}"
            if d.effect_size is not None and d.effect_size_name
            else "-"
        )
        rows.append(
            [
                dep_lbl,
                d.test_type,
                grp_desc,
                stat_str,
                format_num(d.p_value, 3),
                eff_str,
            ]
        )
    _populate_table(doc, ["因变量/配对项", "检验类型", "各组描述 (M ± SD)", "统计量", "p", "效应量"], rows)
    _add_table_note(doc, "注：* p < 0.05，** p < 0.01，*** p < 0.001。")
    return table_idx + 1


def _add_correlation_tables(
    doc: Document,
    corrs: list[CorrelationMatrixResult],
    var_labels: Optional[dict[str, str]],
    table_idx: int,
) -> int:
    for cm in corrs:
        _add_table_title(doc, f"表 {table_idx} 核心变量描述统计与相关矩阵（{cm.method.title()}）")
        n_vars = len(cm.variables)
        headers = ["变量", "M", "SD"] + [str(i + 1) for i in range(n_vars)]
        rows: list[list[str]] = []
        for i, vx in enumerate(cm.variables):
            row = [
                f"{i + 1}. {_display_name(vx, var_labels)}",
                format_num(cm.means.get(vx), 3),
                format_num(cm.sds.get(vx), 3),
            ]
            for j, vy in enumerate(cm.variables):
                if j > i:
                    row.append("")
                elif j == i:
                    row.append("1")
                else:
                    r_val = cm.matrix.get(vx, {}).get(vy)
                    if r_val is None:
                        r_val = cm.matrix.get(vy, {}).get(vx)
                    p_val = cm.p_matrix.get(vx, {}).get(vy)
                    if p_val is None:
                        p_val = cm.p_matrix.get(vy, {}).get(vx)
                    row.append(
                        f"{r_val:.3f}{format_sig_stars(p_val)}" if r_val is not None else "-"
                    )
            rows.append(row)
        _populate_table(doc, headers, rows)
        _add_table_note(doc, "注：* p < 0.05，** p < 0.01，*** p < 0.001。")
        table_idx += 1
    return table_idx


def _add_regression_tables(
    doc: Document,
    regs: list[RegressionModelResult],
    var_labels: Optional[dict[str, str]],
    table_idx: int,
) -> int:
    if not regs:
        return table_idx
    dep_lbl = _display_name(regs[0].dependent_var, var_labels)
    _add_table_title(doc, f"表 {table_idx} 以「{dep_lbl}」为因变量的分层回归分析")
    rows: list[list[str]] = []
    for rm in regs:
        for idx, pred in enumerate(rm.predictors):
            rows.append(
                [
                    f"模型 {rm.model_index}" if idx == 0 else "",
                    _display_name(pred.predictor, var_labels),
                    format_num(pred.b, 3),
                    format_num(pred.se, 3),
                    format_num(pred.beta, 3),
                    f"{pred.t:.3f}{format_sig_stars(pred.p_value)}",
                    format_num(pred.vif, 3),
                ]
            )
        rows.append(
            [
                f"模型 {rm.model_index} 汇总",
                f"R² = {format_num(rm.r_squared, 3)}",
                f"调整 R² = {format_num(rm.adj_r_squared, 3)}",
                f"ΔR² = {format_num(rm.delta_r_squared, 3)}",
                f"F = {format_num(rm.f_value, 3)}{format_sig_stars(rm.f_p_value)}",
                f"p = {format_num(rm.f_p_value, 3)}",
                "-",
            ]
        )
    _populate_table(doc, ["模型层级", "预测变量", "B", "SE", "β", "t", "VIF"], rows)
    _add_table_note(doc, "注：* p < 0.05，** p < 0.01，*** p < 0.001。")
    return table_idx + 1


def _add_mediation_tables(
    doc: Document,
    meds: list[MediationResult],
    var_labels: Optional[dict[str, str]],
    table_idx: int,
) -> int:
    for med in meds:
        x_lbl = _display_name(med.x, var_labels)
        y_lbl = _display_name(med.y, var_labels)
        m_lbl = "、".join(_display_name(m, var_labels) for m in med.mediators)

        # 表 5：中介效应回归路径表
        _add_table_title(doc, f"表 {table_idx} 中介效应回归路径检验（{x_lbl} → {m_lbl} → {y_lbl}）")
        path_rows: list[list[str]] = []
        for p in med.paths:
            from_lbl = _display_name(p.from_var or "", var_labels)
            to_lbl = _display_name(p.to_var or "", var_labels)
            path_rows.append(
                [
                    p.name,
                    f"{from_lbl} → {to_lbl}",
                    f"{p.effect:.4f}{format_sig_stars(p.p_value)}",
                    format_num(p.se, 4),
                    format_num(p.t, 3),
                    format_num(p.p_value, 4),
                ]
            )
        _populate_table(doc, ["路径", "方向", "系数", "SE", "t", "p"], path_rows)
        _add_table_note(doc, "注：* p < 0.05，** p < 0.01，*** p < 0.001。")
        table_idx += 1

        # 表 6：Bootstrap 总效应/直接效应/间接效应分解表
        _add_table_title(doc, f"表 {table_idx} Bootstrap 总效应、直接效应与间接效应分解表")
        boot_rows: list[list[str]] = [
            [
                "总效应 (c)",
                format_num(med.c, 4),
                format_num(med.c_se, 4),
                "-",
                "100.00%",
                f"p = {format_num(med.c_p, 4)}",
            ],
            [
                "直接效应 (c')",
                format_num(med.c_prime, 4),
                format_num(med.c_prime_se, 4),
                "-",
                f"{(abs(med.c_prime / med.c) * 100):.2f}%" if abs(med.c) > 1e-12 else "-",
                f"p = {format_num(med.c_prime_p, 4)}",
            ],
            [
                "总间接效应 (a×b)",
                format_num(med.indirect_effect, 4),
                format_num(med.boot_se, 4),
                f"[{med.boot_llci:.4f}, {med.boot_ulci:.4f}]",
                (
                    f"{med.effect_ratio_pct:.2f}%"
                    if med.effect_ratio_pct is not None
                    else (
                        f"|ab/c'|={med.suppression_ratio_pct:.2f}%"
                        if med.suppression_ratio_pct is not None
                        else "-"
                    )
                ),
                med.conclusion_label_zh or _CONCLUSION_ZH[med.conclusion],
            ],
        ]
        for ie in med.indirect_effects:
            if len(med.indirect_effects) > 1:
                boot_rows.append(
                    [
                        f"间接路径 ({_display_name(ie.mediator, var_labels)})",
                        format_num(ie.effect, 4),
                        format_num(ie.boot_se, 4),
                        f"[{ie.boot_llci:.4f}, {ie.boot_ulci:.4f}]",
                        f"{ie.effect_ratio_pct:.2f}%" if ie.effect_ratio_pct is not None else "-",
                        ie.conclusion_label_zh or _CONCLUSION_ZH[ie.conclusion],
                    ]
                )
        _populate_table(
            doc,
            ["效应类型", "效应值", "SE / BootSE", "95% BootCI", "效应占比", "判定结论"],
            boot_rows,
        )
        note = f"注：Bootstrap 重抽样次数为 {med.bootstrap_samples}；95% 置信区间不含 0 表示效应显著。"
        if med.warning_note:
            note += f" {med.warning_note}"
        _add_table_note(doc, note)
        table_idx += 1

    return table_idx


def export_analysis_report_docx(
    bundle: ParsedAnalysisBundle,
    output_path: Union[str, Path],
    title: str = "教育心理学实证统计分析结果报告（标准三线表）",
    var_labels: Optional[dict[str, str]] = None,
    narrative_text: Optional[str] = None,
    chart_images: Optional[list[tuple[str, Path]]] = None,
) -> Path:
    """将 ParsedAnalysisBundle 导出为包含标准三线表与论文图表的 Word (.docx) 文档。"""
    doc = Document()
    h = doc.add_heading(title, level=1)
    for run in h.runs:
        run.font.name = "Times New Roman"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")

    table_idx = 1
    if bundle.descriptives:
        table_idx = _add_descriptives_tables(doc, bundle.descriptives, var_labels, table_idx)
    if bundle.differences:
        table_idx = _add_difference_tables(doc, bundle.differences, var_labels, table_idx)
    if bundle.correlations:
        table_idx = _add_correlation_tables(doc, bundle.correlations, var_labels, table_idx)
    if bundle.regressions:
        table_idx = _add_regression_tables(doc, bundle.regressions, var_labels, table_idx)
    if bundle.mediations:
        table_idx = _add_mediation_tables(doc, bundle.mediations, var_labels, table_idx)

    valid_charts = [(cap, Path(p)) for cap, p in (chart_images or []) if Path(p).exists()]
    if valid_charts:
        ch_heading = doc.add_heading("统计分析图表", level=2)
        for run in ch_heading.runs:
            run.font.name = "Times New Roman"
            run._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
        for fig_idx, (caption, img_path) in enumerate(valid_charts, 1):
            p_img = doc.add_paragraph()
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img.paragraph_format.space_before = Pt(6)
            p_img.paragraph_format.space_after = Pt(4)
            p_img.add_run().add_picture(str(img_path), width=Inches(5.6))

            p_cap = doc.add_paragraph()
            p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_cap.paragraph_format.space_before = Pt(0)
            p_cap.paragraph_format.space_after = Pt(12)
            cap_run = p_cap.add_run(f"图 {fig_idx}  {caption}")
            cap_run.font.name = "Times New Roman"
            cap_run._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
            cap_run.font.size = Pt(10.5)

    if narrative_text:
        doc.add_heading("研究结果学术解读", level=2)
        for para in narrative_text.splitlines():
            if para.strip():
                p = doc.add_paragraph(para.strip())
                for r in p.runs:
                    r.font.name = "Times New Roman"
                    r._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
                    r.font.size = Pt(10.5)

    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path
