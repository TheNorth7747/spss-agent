"""论文统计图表渲染、Word 插图嵌入、SPSS 原生图表语法与 API 端点测试。"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pandas as pd
from docx import Document
from fastapi.testclient import TestClient

from src.config import AppConfig
from src.api.server import create_app
from src.core.syntax_builder import SyntaxBuilder, validate_oms_balance
from src.exporters.docx_tables import export_analysis_report_docx
from src.exporters.statistical_charts import (
    build_auto_chart_specs,
    render_statistical_chart,
)
from src.schemas.analysis import (
    AnalysisPipelineConfig,
    DescriptivesConfig,
    DifferenceConfig,
)
from src.schemas.charts import ChartSpec
from src.schemas.cleaning import VariableMapping
from src.schemas.results import (
    CorrelationMatrixResult,
    DescriptivesResult,
    DifferenceTestResult,
    FrequencyRow,
    FrequencyTableResult,
    GroupStat,
    ParsedAnalysisBundle,
)


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Class": [1, 1, 1, 1, 2, 2, 2, 2],
            "Gender": [1, 2, 1, 2, 1, 2, 1, 2],
            "Thinking": [42.0, 45.0, 44.0, 46.0, 44.0, 46.0, 47.0, 45.0],
            "Language": [130.0, 132.0, 129.0, 134.0, 136.0, 135.0, 133.0, 137.0],
            "HelpSeek": [14.0, 15.0, 13.0, 14.0, 15.0, 16.0, 14.0, 15.0],
        }
    )


def _sample_bundle() -> ParsedAnalysisBundle:
    return ParsedAnalysisBundle(
        descriptives=DescriptivesResult(
            frequencies=[
                FrequencyTableResult(
                    variable="Class",
                    label="班级",
                    rows=[
                        FrequencyRow(category="中一班", count=4, percent=50.0),
                        FrequencyRow(category="中二班", count=4, percent=50.0),
                    ],
                    total_n=8,
                )
            ]
        ),
        differences=[
            DifferenceTestResult(
                test_type="independent_t",
                dependent_var="Thinking",
                group_var="Class",
                group_stats=[
                    GroupStat(group="中一班", n=4, mean=44.25, sd=1.71),
                    GroupStat(group="中二班", n=4, mean=45.50, sd=1.29),
                ],
                statistic_name="t",
                statistic=-1.17,
                df=6.0,
                p_value=0.286,
            ),
            DifferenceTestResult(
                test_type="independent_t",
                dependent_var="Language",
                group_var="Class",
                group_stats=[
                    GroupStat(group="中一班", n=4, mean=131.25, sd=2.22),
                    GroupStat(group="中二班", n=4, mean=135.25, sd=1.71),
                ],
                statistic_name="t",
                statistic=-2.86,
                df=6.0,
                p_value=0.029,
            ),
            DifferenceTestResult(
                test_type="independent_t",
                dependent_var="HelpSeek",
                group_var="Class",
                group_stats=[
                    GroupStat(group="中一班", n=4, mean=14.00, sd=0.82),
                    GroupStat(group="中二班", n=4, mean=15.00, sd=0.82),
                ],
                statistic_name="t",
                statistic=-1.73,
                df=6.0,
                p_value=0.134,
            ),
        ],
        correlations=[
            CorrelationMatrixResult(
                method="pearson",
                variables=["Thinking", "Language", "HelpSeek"],
                matrix={
                    "Thinking": {"Thinking": 1.0, "Language": 0.62, "HelpSeek": 0.35},
                    "Language": {"Thinking": 0.62, "Language": 1.0, "HelpSeek": 0.48},
                    "HelpSeek": {"Thinking": 0.35, "Language": 0.48, "HelpSeek": 1.0},
                },
                p_matrix={
                    "Thinking": {"Thinking": None, "Language": 0.012, "HelpSeek": 0.21},
                    "Language": {"Thinking": 0.012, "Language": None, "HelpSeek": 0.045},
                    "HelpSeek": {"Thinking": 0.21, "Language": 0.045, "HelpSeek": None},
                },
            )
        ],
    )


def test_render_all_custom_chart_types_and_heatmap(tmp_path: Path) -> None:
    df = _sample_df()
    bundle = _sample_bundle()
    var_labels = {
        "Class": "班级",
        "Gender": "性别",
        "Thinking": "思考",
        "Language": "语言伴随",
        "HelpSeek": "求助",
    }
    value_labels = {
        "Class": {1: "中一班", 2: "中二班"},
        "Gender": {1: "男", 2: "女"},
    }

    specs = [
        ChartSpec(
            id="grouped_multi",
            chart_type="grouped_bar",
            title="中一班与中二班各行为维度均值对比",
            x_var="Class",
            y_vars=["Thinking", "Language", "HelpSeek"],
            palette="academic_blue",
            show_values=True,
        ),
        ChartSpec(
            id="grouped_crosstab",
            chart_type="grouped_bar",
            title="班级与性别分布交叉柱状图",
            x_var="Class",
            hue_var="Gender",
            aggregation="count",
        ),
        ChartSpec(
            id="single_bar",
            chart_type="bar",
            title="各班级求助均值",
            x_var="Class",
            y_vars=["HelpSeek"],
            show_values=True,
        ),
        ChartSpec(
            id="error_bar_chart",
            chart_type="error_bar",
            title="各班级语言伴随均值与标准差",
            x_var="Class",
            y_vars=["Language"],
            show_error_bars=True,
        ),
        ChartSpec(
            id="line_chart",
            chart_type="line",
            title="各班级多维度均值折线趋势",
            x_var="Class",
            y_vars=["Thinking", "HelpSeek"],
            show_values=True,
        ),
        ChartSpec(
            id="boxplot_chart",
            chart_type="boxplot",
            title="各班级思考得分箱线图",
            x_var="Class",
            y_vars=["Thinking"],
        ),
        ChartSpec(
            id="scatter_chart",
            chart_type="scatter",
            title="思考与语言伴随散点回归图",
            x_var="Thinking",
            y_vars=["Language"],
            hue_var="Class",
        ),
        ChartSpec(
            id="heatmap_chart",
            chart_type="corr_heatmap",
            title="维度相关热力图",
            auto_bundle_ref="corr:0",
        ),
    ]

    for spec in specs:
        out_png = tmp_path / f"{spec.id}.png"
        render_statistical_chart(
            spec,
            out_png,
            df=df,
            bundle=bundle,
            var_labels=var_labels,
            value_labels=value_labels,
            dpi=300,
            save_svg=True,
        )
        assert out_png.exists()
        assert out_png.read_bytes()[:4] == b"\x89PNG"
        out_svg = out_png.with_suffix(".svg")
        assert out_svg.exists()
        assert "<svg" in out_svg.read_text(encoding="utf-8")


def test_build_auto_chart_specs_and_docx_embedding(tmp_path: Path) -> None:
    df = _sample_df()
    bundle = _sample_bundle()
    mappings = [
        VariableMapping(original_name="Class", spss_name="Class", label="班级", role="demographic", measure="nominal", value_labels={1: "中一班", 2: "中二班"}),
        VariableMapping(original_name="Thinking", spss_name="Thinking", label="思考", role="score", measure="scale"),
        VariableMapping(original_name="Language", spss_name="Language", label="语言伴随", role="score", measure="scale"),
        VariableMapping(original_name="HelpSeek", spss_name="HelpSeek", label="求助", role="score", measure="scale"),
    ]
    specs = build_auto_chart_specs(bundle, df=df, mappings=mappings)
    refs = [s.auto_bundle_ref for s in specs]
    assert "diff_multi" in refs
    assert "freq:0" in refs
    assert "corr:0" in refs

    chart_images: list[tuple[str, Path]] = []
    for idx, spec in enumerate(specs):
        out_png = tmp_path / f"auto_{idx}.png"
        render_statistical_chart(
            spec,
            out_png,
            df=df,
            bundle=bundle,
            var_labels={m.spss_name: m.label for m in mappings},
            value_labels={"Class": {1: "中一班", 2: "中二班"}},
            dpi=300,
            save_svg=False,
        )
        chart_images.append((spec.title, out_png))

    docx_path = tmp_path / "report.docx"
    export_analysis_report_docx(
        bundle,
        docx_path,
        title="测试报告",
        var_labels={m.spss_name: m.label for m in mappings},
        chart_images=chart_images,
    )
    doc = Document(str(docx_path))
    assert len(doc.inline_shapes) == len(chart_images)
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "图 1" in full_text


def test_spss_native_chart_syntax_emission_and_oms_balance(tmp_path: Path) -> None:
    pipeline = AnalysisPipelineConfig(
        data_file=str(tmp_path / "cleaned.sav"),
        oms_xml_path=str(tmp_path / "oms.xml"),
        descriptives=DescriptivesConfig(
            categorical_vars=["Class"],
            continuous_vars=["Thinking"],
        ),
        differences=[
            DifferenceConfig(
                test_type="oneway_anova",
                dependent_vars=["Thinking", "Language"],
                group_var="Class",
            )
        ],
        include_spss_charts=True,
    )
    builder = SyntaxBuilder()
    syntax = builder.build_pipeline_syntax(pipeline)
    assert "/BARCHART FREQ" in syntax
    assert "/PLOT MEANS" in syntax
    assert "GRAPH /BAR(SIMPLE)=MEAN(Thinking) BY Class." in syntax
    assert "GRAPH /BAR(SIMPLE)=MEAN(Language) BY Class." in syntax
    assert validate_oms_balance(syntax)


def test_step5_chart_endpoints_and_export_all_zip(tmp_path: Path) -> None:
    cfg = AppConfig(workspace_dir=tmp_path / "ws")
    app = create_app(config=cfg, env_path=tmp_path / ".env")
    client = TestClient(app)

    r_demo = client.post("/api/step1/load-demo")
    assert r_demo.status_code == 200
    s_demo = r_demo.json()
    r_clean = client.post(
        "/api/step2/clean-diagnose",
        json={"rules": {"dimensions": s_demo["dimensions"]}},
    )
    assert r_clean.status_code == 200
    r_sample = client.post("/api/step4/load-sample-outputs")
    assert r_sample.status_code == 200
    snap = r_sample.json()
    assert len(snap["charts"]) >= 1

    r_list = client.get("/api/step5/charts")
    assert r_list.status_code == 200
    charts = r_list.json()["charts"]
    assert len(charts) == len(snap["charts"])

    first_id = charts[0]["id"]
    r_img = client.get(f"/api/step5/charts/{first_id}/image")
    assert r_img.status_code == 200
    assert r_img.content[:4] == b"\x89PNG"

    # 创建自定义论文柱状图（使用样例数据中的数值/分组变量）
    vars_info = snap["dataset"]["mappings"]
    x_var = next((v["spss_name"] for v in vars_info if v["measure"] in ("nominal", "ordinal")), vars_info[0]["spss_name"])
    y_var = next((v["spss_name"] for v in vars_info if v["measure"] == "scale" and v["spss_name"] != x_var), vars_info[-1]["spss_name"])

    r_custom = client.post(
        "/api/step5/charts/custom",
        json={
            "chart_type": "bar",
            "title": "自定义测试柱状图",
            "x_var": x_var,
            "y_vars": [y_var],
            "aggregation": "mean",
            "palette": "warm_academic",
            "show_values": True,
            "included_in_export": True,
        },
    )
    assert r_custom.status_code == 200
    custom_charts = [c for c in r_custom.json()["charts"] if c["source"] == "custom"]
    assert len(custom_charts) == 1
    custom_id = custom_charts[0]["id"]

    r_patch = client.patch(
        f"/api/step5/charts/{custom_id}",
        json={"title": "更新后的图表标题", "show_error_bars": True},
    )
    assert r_patch.status_code == 200
    updated = next(c for c in r_patch.json()["charts"] if c["id"] == custom_id)
    assert updated["title"] == "更新后的图表标题"
    assert updated["show_error_bars"] is True

    export_dir = tmp_path / "user_export"
    r_exp = client.post("/api/step5/export-all", json={"target_dir": str(export_dir)})
    assert r_exp.status_code == 200
    artifacts = r_exp.json()["export_artifacts"]
    docx_file = Path(artifacts["docx"])
    zip_file = Path(artifacts["zip"])
    assert docx_file.exists()
    assert zip_file.exists()

    doc = Document(str(docx_file))
    assert len(doc.inline_shapes) >= 1

    with zipfile.ZipFile(zip_file, "r") as zf:
        names = zf.namelist()
    assert any(n.startswith("chart_") and n.endswith(".png") for n in names)
    assert any(n.startswith("chart_") and n.endswith(".svg") for n in names)

    r_del = client.delete(f"/api/step5/charts/{custom_id}")
    assert r_del.status_code == 200
    assert all(c["id"] != custom_id for c in r_del.json()["charts"])
