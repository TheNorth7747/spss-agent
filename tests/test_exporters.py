"""M5 学术成果导出器单元测试：Word 标准三线表 OOXML 断言与 300 DPI 中介路径图。"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from PIL import Image

from src.core.parsers.oms_xml_parser import parse_oms_xml_file
from src.core.parsers.process_txt_parser import parse_process_txt_file
from src.exporters.docx_tables import export_analysis_report_docx
from src.exporters.mediation_plot import plot_mediation_diagram

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _get_border_attrs(borders_el, edge: str) -> tuple[str | None, str | None]:
    node = borders_el.find(qn(f"w:{edge}"))
    if node is None:
        return None, None
    return node.get(qn("w:val")), node.get(qn("w:sz"))


def test_docx_three_line_tables_ooxml_and_stars(tmp_path: Path) -> None:
    bundle = parse_oms_xml_file(FIXTURES_DIR / "sample_oms_output.xml")
    bundle.mediations = parse_process_txt_file(FIXTURES_DIR / "process_partial_mediation.txt")

    out_docx = tmp_path / "report.docx"
    export_analysis_report_docx(
        bundle=bundle,
        output_path=out_docx,
        var_labels={
            "Motivation": "学习动机",
            "SelfEfficacy": "自我效能感",
            "MentalHealth": "心理健康",
            "PostScore": "后测总分",
        },
        narrative_text="学习动机通过自我效能感对心理健康产生显著部分中介效应。",
    )
    assert out_docx.exists()

    doc = Document(str(out_docx))
    # 覆盖全部 6 类表（含频数表 + 描述表 + 差异表 + 相关矩阵 + 分层回归 + 中介路径 + Bootstrap 分解 = 7 张表）
    assert len(doc.tables) >= 6

    for table in doc.tables:
        tbl_borders = table._tbl.tblPr.find(qn("w:tblBorders"))
        assert tbl_borders is not None
        assert _get_border_attrs(tbl_borders, "top") == ("single", "12")
        assert _get_border_attrs(tbl_borders, "bottom") == ("single", "12")
        assert _get_border_attrs(tbl_borders, "insideV")[0] == "none"

        # 表头行：顶线 1.5pt (12)、栏目底线 0.75pt (6)、无竖线
        header_borders = table.rows[0].cells[0]._tc.get_or_add_tcPr().find(qn("w:tcBorders"))
        assert header_borders is not None
        assert _get_border_attrs(header_borders, "top") == ("single", "12")
        assert _get_border_attrs(header_borders, "bottom") == ("single", "6")
        assert _get_border_attrs(header_borders, "left")[0] == "none"
        assert _get_border_attrs(header_borders, "right")[0] == "none"

        # 末行：底线 1.5pt (12)
        last_borders = table.rows[-1].cells[0]._tc.get_or_add_tcPr().find(qn("w:tcBorders"))
        assert last_borders is not None
        assert _get_border_attrs(last_borders, "bottom") == ("single", "12")

    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "注：" in full_text
    assert "***" in full_text or "**" in full_text


def test_mediation_plot_300dpi_all_conclusions(tmp_path: Path) -> None:
    fixtures = [
        "process_not_significant.txt",
        "process_full_mediation.txt",
        "process_partial_mediation.txt",
        "process_suppression.txt",
    ]
    labels = {
        "Motivation": "学习动机",
        "SelfEfficacy": "自我效能感",
        "MentalHealth": "心理健康",
    }

    for fname in fixtures:
        med = parse_process_txt_file(FIXTURES_DIR / fname)[0]
        png_path = tmp_path / f"{Path(fname).stem}.png"
        out = plot_mediation_diagram(
            med,
            output_path=png_path,
            var_labels=labels,
            dpi=300,
            save_svg=True,
        )
        assert out.exists()
        assert out.with_suffix(".svg").exists()
        with Image.open(out) as img:
            dpi_info = img.info.get("dpi")
            assert dpi_info is not None
            assert abs(dpi_info[0] - 300.0) < 1.0
            assert img.size[0] > 1000
