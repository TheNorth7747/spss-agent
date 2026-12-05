"""spss-agent Streamlit 五步向导式交互工作台。

严格遵循架构原则：计算确定性，语义智能化。
UI 仅负责参数采集、状态展示与文件下载，全部统计计算与排版由 src/ 确定性引擎完成。
"""

from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path

import pandas as pd
import streamlit as st

from src.config import PROJECT_ROOT, load_config
from src.core.cleaner import clean_survey_data
from src.core.data_loader import load_survey_data
from src.core.diagnostics import run_diagnostics
from src.core.parsers.oms_xml_parser import parse_oms_xml_file
from src.core.parsers.process_txt_parser import parse_process_txt_file
from src.core.spss_runner import SPSSRunner
from src.core.syntax_builder import SyntaxBuilder, validate_oms_balance
from src.exporters.docx_tables import export_analysis_report_docx
from src.exporters.mediation_plot import plot_mediation_diagram
from src.llm.client import LLMClient, audit_narrative_numbers
from src.schemas.analysis import (
    AnalysisPipelineConfig,
    CorrelationConfig,
    DescriptivesConfig,
    DifferenceConfig,
    MediationConfig,
    RegressionConfig,
)
from src.schemas.cleaning import AttentionCheckRule, CleaningRuleConfig, ScaleDimensionConfig
from src.schemas.results import MediationConclusion, ParsedAnalysisBundle

st.set_page_config(
    page_title="spss-agent | 教育心理学实证分析工作台",
    page_icon="📊",
    layout="wide",
)

STEPS = [
    "1. 数据导入与量表映射",
    "2. 规则清洗与指标诊断",
    "3. 分析配置与语法预览",
    "4. SPSS 执行与产物回读",
    "5. 三线表/路径图/解读导出",
]


def _init_state() -> None:
    if "app_config" not in st.session_state:
        st.session_state.app_config = load_config()
    defaults = {
        "current_step": 0,
        "dataset": None,
        "dimensions": [],
        "cleaned_df": None,
        "cleaning_rules": None,
        "cleaning_summary": None,
        "diagnostics": None,
        "pipeline_config": None,
        "generated_syntax": "",
        "spss_run_result": None,
        "parsed_bundle": None,
        "interpretation": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _render_sidebar() -> None:
    st.sidebar.title("📊 spss-agent")
    st.sidebar.caption("计算确定性 · 语义智能化")
    selected = st.sidebar.radio(
        "工作流向导",
        options=list(range(len(STEPS))),
        format_func=lambda i: STEPS[i],
        index=st.session_state.current_step,
    )
    st.session_state.current_step = selected

    st.sidebar.divider()
    with st.sidebar.expander("⚙️ 环境与路径配置 (.env)", expanded=False):
        cfg = st.session_state.app_config
        spss_exe = st.text_input(
            "SPSS 可执行文件路径",
            value=str(cfg.spss_executable_path or ""),
            placeholder=r"C:\Program Files\IBM\SPSS Statistics\stats.exe",
        )
        process_path = st.text_input(
            "PROCESS 宏文件路径 (.sps)",
            value=str(cfg.process_macro_path or ""),
            placeholder=r"C:\SPSS\PROCESS\process.sps",
        )
        api_key = st.text_input("LLM API Key", value=cfg.llm_api_key or "", type="password")
        base_url = st.text_input("LLM Base URL", value=cfg.llm_base_url)
        model = st.text_input("LLM Model", value=cfg.llm_model)
        if st.button("保存当前会话配置"):
            st.session_state.app_config = cfg.model_copy(
                update={
                    "spss_executable_path": Path(spss_exe) if spss_exe.strip() else None,
                    "process_macro_path": Path(process_path) if process_path.strip() else None,
                    "llm_api_key": api_key.strip() or None,
                    "llm_base_url": base_url.strip() or "https://api.openai.com/v1",
                    "llm_model": model.strip() or "gpt-4o-mini",
                }
            )
            st.success("会话配置已更新")


def _step_1_import() -> None:
    st.header("Step 1：数据导入与量表结构映射")
    col_up, col_demo = st.columns([3, 1])
    with col_up:
        uploaded = st.file_uploader(
            "上传问卷原始数据（支持 .xlsx / .csv / .sav）",
            type=["xlsx", "xls", "csv", "sav"],
        )
    with col_demo:
        st.write("")
        st.write("")
        sample_csv = PROJECT_ROOT / "tests" / "fixtures" / "sample_edu_psych_survey.csv"
        if sample_csv.exists() and st.button("加载内置教育心理学示例问卷", use_container_width=True):
            st.session_state.dataset = load_survey_data(sample_csv)
            st.success("已加载内置 200 份示例问卷")

    if uploaded is not None:
        suffix = Path(uploaded.name).suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(uploaded.getbuffer())
            tmp_path = Path(tmp.name)
        st.session_state.dataset = load_survey_data(tmp_path)
        st.success(f"成功读取 {uploaded.name}（{len(st.session_state.dataset.df)} 行 × {len(st.session_state.dataset.df.columns)} 列）")

    ds = st.session_state.dataset
    if ds is None:
        st.info("请先上传问卷数据或点击右侧按钮加载内置示例问卷。")
        return

    st.subheader("变量映射与数据预览")
    map_df = pd.DataFrame(
        [
            {
                "SPSS 变量名": m.spss_name,
                "原始题干/列名": m.original_name,
                "测量尺度": m.measure,
                "值标签数": len(m.value_labels),
            }
            for m in ds.mappings
        ]
    )
    st.dataframe(map_df, use_container_width=True, height=220)
    st.dataframe(ds.df.head(8), use_container_width=True)

    st.subheader("量表维度与反向计分设置")
    with st.expander("🤖 使用 AI 自动识别量表维度与反向题（可选）", expanded=False):
        scale_desc = st.text_area(
            "粘贴量表说明（如：Q1-Q4 为学习动机维度，其中 Q3 为反向计分；Q5-Q8 为自我效能感）",
            height=100,
        )
        if st.button("AI 识别量表结构"):
            try:
                llm = LLMClient.from_config(st.session_state.app_config)
                suggestion = llm.parse_scale_structure(ds.mappings, scale_desc)
                st.session_state.dimensions = [d.model_dump() for d in suggestion.dimensions]
                st.success(f"已识别 {len(suggestion.dimensions)} 个维度")
            except Exception as exc:
                st.error(f"AI 识别失败：{exc}")

    # 手动新增维度
    all_cols = list(ds.df.columns)
    with st.form("add_dim_form"):
        c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
        dim_name = c1.text_input("维度英文变量名", placeholder="Motivation")
        dim_label = c2.text_input("维度中文名称", placeholder="学习动机")
        min_v = c3.number_input("量表最小值", value=1.0)
        max_v = c4.number_input("量表最大值", value=5.0)
        dim_items = st.multiselect("包含题项", options=all_cols)
        rev_items = st.multiselect("反向计分题项", options=dim_items)
        agg = st.radio("合成方式", options=["mean", "sum"], horizontal=True)
        if st.form_submit_button("添加维度"):
            try:
                dim_cfg = ScaleDimensionConfig(
                    name=dim_name.strip(),
                    label=dim_label.strip() or dim_name.strip(),
                    items=dim_items,
                    reverse_items=rev_items,
                    min_val=float(min_v),
                    max_val=float(max_v),
                    aggregation=agg,
                )
                st.session_state.dimensions.append(dim_cfg.model_dump())
                st.success(f"已添加维度 {dim_cfg.name}")
            except Exception as exc:
                st.error(f"维度配置无效：{exc}")

    if st.session_state.dimensions:
        st.write("已配置维度：", st.session_state.dimensions)
        if st.button("清空已配置维度"):
            st.session_state.dimensions = []
            st.rerun()


def _step_2_clean_diagnose() -> None:
    st.header("Step 2：固定规则清洗与本地心理测量诊断")
    ds = st.session_state.dataset
    if ds is None:
        st.warning("请先在 Step 1 导入数据。")
        return

    cols = list(ds.df.columns)
    c1, c2, c3 = st.columns(3)
    dur_col = c1.selectbox("作答时长列（可选）", options=["(不使用)"] + cols)
    min_dur = c2.number_input("最短作答时长（秒）", min_value=0.0, value=30.0)
    median_ratio = c3.number_input("低于中位数比例剔除（0 表示不启用）", min_value=0.0, max_value=1.0, value=0.0, step=0.05)

    c4, c5, c6 = st.columns(3)
    max_consec = c4.number_input("连续相同作答剔除阈值（0 表示不启用）", min_value=0, value=8)
    drop_zero = c5.checkbox("剔除行标准差为 0 的全选同值样本", value=True)
    max_miss = c6.slider("单行最大缺失比例", min_value=0.0, max_value=1.0, value=0.2, step=0.05)

    c7, c8, c9 = st.columns(3)
    attn_col = c7.selectbox("测谎题/注意力检测列（可选）", options=["(不使用)"] + cols)
    attn_val = c8.text_input("测谎题唯一正确答案", value="3")
    impute_method = c9.selectbox("保留样本缺失值填补", options=["none", "mean", "median", "mode"])

    if st.button("🚀 执行清洗与信效度预检", type="primary"):
        dims = [ScaleDimensionConfig.model_validate(d) for d in st.session_state.dimensions]
        attn_rules = (
            [AttentionCheckRule(column=attn_col, expected_value=attn_val)]
            if attn_col != "(不使用)"
            else []
        )
        rules = CleaningRuleConfig(
            duration_column=None if dur_col == "(不使用)" else dur_col,
            min_duration_seconds=min_dur if dur_col != "(不使用)" else None,
            min_duration_median_ratio=median_ratio if (dur_col != "(不使用)" and median_ratio > 0) else None,
            max_consecutive_same=int(max_consec) if max_consec >= 2 else None,
            drop_zero_variance=drop_zero,
            attention_checks=attn_rules,
            max_missing_ratio=max_miss,
            missing_imputation=impute_method,
            dimensions=dims,
            variable_mappings=ds.mappings,
        )
        cleaned_df, summary = clean_survey_data(ds.df, rules)
        diag = run_diagnostics(cleaned_df, dims)
        st.session_state.cleaning_rules = rules
        st.session_state.cleaned_df = cleaned_df
        st.session_state.cleaning_summary = summary
        st.session_state.diagnostics = diag

    summary = st.session_state.cleaning_summary
    diag = st.session_state.diagnostics
    if summary is not None:
        m1, m2, m3 = st.columns(3)
        m1.metric("原始样本数", summary.total_rows)
        m2.metric("有效样本数", summary.valid_rows)
        m3.metric("剔除废卷数", summary.removed_total)
        st.json(summary.removed_by_reason)

    if diag is not None:
        if diag.validity:
            st.info(
                f"整体效度预检：KMO = {diag.validity.kmo:.3f} | "
                f"Bartlett χ² = {diag.validity.bartlett_chi2:.2f} (df={diag.validity.bartlett_df}, p={diag.validity.bartlett_p:.4g})"
            )
        for rel in diag.reliability:
            with st.expander(f"维度「{rel.label}」信度诊断：Cronbach's α = {rel.cronbach_alpha:.3f}", expanded=True):
                for rec in rel.recommendations:
                    st.write(f"- {rec}")
                st.dataframe(pd.DataFrame([it.model_dump() for it in rel.items]), use_container_width=True)
        if diag.distributions:
            st.subheader("维度正态性与极端值预检")
            st.dataframe(pd.DataFrame([d.model_dump() for d in diag.distributions]), use_container_width=True)


def _step_3_analysis_config() -> None:
    st.header("Step 3：五大统计分析配置与 SPSS 语法预览")
    df = st.session_state.cleaned_df if st.session_state.cleaned_df is not None else (
        st.session_state.dataset.df if st.session_state.dataset else None
    )
    if df is None:
        st.warning("请先在 Step 1/2 导入并清洗数据。")
        return

    cols = list(df.columns)
    with st.expander("🤖 自然语言研究设计转分析配置 JSON（可选）", expanded=False):
        nl_req = st.text_area(
            "描述您的研究设计（例如：分析性别和年级频数，检验实验班与对照班后测差异，并检验 X 通过 M 对 Y 的中介效应）"
        )
        if st.button("AI 生成分析配置"):
            try:
                llm = LLMClient.from_config(st.session_state.app_config)
                ds = st.session_state.dataset
                avail = [{"spss_name": c, "label": ds.variable_labels.get(c, c)} for c in cols]
                cfg = llm.plan_analysis_from_nl(avail, nl_req)
                st.session_state.pipeline_config = cfg
                st.success("已生成分析配置，可在下方核对微调。")
            except Exception as exc:
                st.error(f"AI 规划失败：{exc}")

    st.subheader("手动配置五大统计模块")
    t1, t2, t3, t4, t5 = st.tabs(["1. 描述统计", "2. 差异检验", "3. 相关分析", "4. 分层回归", "5. 中介效应"])

    with t1:
        cat_vars = st.multiselect("分类人口学变量", options=cols, key="cfg_cat")
        cont_vars = st.multiselect("连续量表变量", options=cols, key="cfg_cont")
    with t2:
        enable_diff = st.checkbox("启用差异检验", value=False)
        diff_type = st.selectbox("检验类型", ["independent_t", "paired_t", "oneway_anova", "ancova"])
        diff_group = st.selectbox("分组变量", options=cols, key="cfg_diff_grp")
        diff_deps = st.multiselect("因变量列表", options=cols, key="cfg_diff_dep")
        diff_covs = st.multiselect("协变量（ANCOVA 前测分数）", options=cols, key="cfg_diff_cov")
    with t3:
        corr_vars = st.multiselect("相关分析变量（至少 2 个）", options=cols, key="cfg_corr")
        corr_method = st.radio("相关方法", ["pearson", "spearman"], horizontal=True)
    with t4:
        enable_reg = st.checkbox("启用多元/分层回归", value=False)
        reg_dep = st.selectbox("回归因变量", options=cols, key="cfg_reg_dep")
        reg_preds = st.multiselect("回归自变量", options=cols, key="cfg_reg_preds")
    with t5:
        enable_med = st.checkbox("启用中介效应（温忠麟三步法 + PROCESS Model 4）", value=False)
        med_x = st.selectbox("自变量 X", options=cols, key="cfg_med_x")
        med_m = st.multiselect("中介变量 M（支持多中介）", options=cols, key="cfg_med_m")
        med_y = st.selectbox("因变量 Y", options=cols, key="cfg_med_y")
        med_covs = st.multiselect("控制变量 / 协变量", options=cols, key="cfg_med_cov")
        med_x_type = st.radio("自变量 X 类型", ["continuous", "binary", "multicategorical"], horizontal=True)
        med_std = st.checkbox("标准化连续变量（禁止对分类 X 标准化）", value=False)
        med_boot = st.number_input("Bootstrap 重抽样次数", min_value=500, max_value=20000, value=5000, step=500)

    if st.button("🔧 编译并预览 SPSS 语法 (.sps)", type="primary"):
        diffs = []
        if enable_diff and diff_deps:
            diffs.append(
                DifferenceConfig(
                    test_type=diff_type,
                    group_var=diff_group,
                    dependent_vars=diff_deps,
                    covariates=diff_covs if diff_type == "ancova" else [],
                )
            )
        corrs = [CorrelationConfig(variables=corr_vars, method=corr_method)] if len(corr_vars) >= 2 else []
        regs = [RegressionConfig(dependent_var=reg_dep, blocks=[reg_preds])] if (enable_reg and reg_preds) else []
        meds = []
        if enable_med and med_m:
            meds.append(
                MediationConfig(
                    x=med_x,
                    mediators=med_m,
                    y=med_y,
                    covariates=med_covs,
                    x_type=med_x_type,
                    x_is_multicategorical=(med_x_type == "multicategorical"),
                    standardize_continuous=med_std,
                    bootstrap_samples=int(med_boot),
                )
            )
        desc_cfg = DescriptivesConfig(categorical_vars=cat_vars, continuous_vars=cont_vars) if (cat_vars or cont_vars) else None

        pipeline = AnalysisPipelineConfig(
            cleaning=st.session_state.cleaning_rules,
            descriptives=desc_cfg,
            differences=diffs,
            correlations=corrs,
            regressions=regs,
            mediations=meds,
            process_macro_path=(
                str(st.session_state.app_config.process_macro_path)
                if st.session_state.app_config.process_macro_path
                else None
            ),
        )
        builder = SyntaxBuilder(st.session_state.app_config.templates_dir)
        syntax = builder.build_pipeline_syntax(pipeline)
        balanced, errs = validate_oms_balance(syntax)
        st.session_state.pipeline_config = pipeline
        st.session_state.generated_syntax = syntax
        if balanced:
            st.success("✅ SPSS 语法编译完成，OMS / OMSEND 双轨闭合校验通过！")
        else:
            st.error(f"OMS 校验异常：{errs}")

    if st.session_state.generated_syntax:
        st.code(st.session_state.generated_syntax, language="sql")


def _step_4_run_spss() -> None:
    st.header("Step 4：SPSS 双模式执行与产物回读")
    pipeline = st.session_state.pipeline_config
    df = st.session_state.cleaned_df if st.session_state.cleaned_df is not None else (
        st.session_state.dataset.df if st.session_state.dataset else None
    )

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("自动 / 半自动执行本地 SPSS")
        if df is not None and pipeline is not None:
            runner = SPSSRunner(st.session_state.app_config)
            ds = st.session_state.dataset
            v_lbls = ds.variable_labels if ds else {}
            val_lbls = ds.value_labels if ds else {}
            if st.button("模式 A：静默调用本地 SPSS 执行", type="primary"):
                res = runner.run_silent(df, pipeline, v_lbls, val_lbls)
                st.session_state.spss_run_result = res
            if st.button("模式 B：导出半自动运行任务包 (.sps + 数据)"):
                res = runner.prepare_manual_bundle(df, pipeline, v_lbls, val_lbls)
                st.session_state.spss_run_result = res
        else:
            st.info("如需从头生成 SPSS 任务包，请先在 Step 3 编译分析配置。")

        run_res = st.session_state.spss_run_result
        if run_res is not None:
            st.write(run_res.message)
            if run_res.process_missing_warning:
                st.warning("检测到 PROCESS 宏可能未加载，已保留温忠麟三步回归结果降级支持。")
            if st.button("🔍 检测运行目录输出并自动解析"):
                ready = SPSSRunner(st.session_state.app_config).check_outputs_ready(
                    run_res.xml_path, run_res.process_txt_path
                )
                if ready.get("xml"):
                    bundle = parse_oms_xml_file(run_res.xml_path)
                    if run_res.process_txt_path and ready.get("process_txt"):
                        bundle.mediations = parse_process_txt_file(run_res.process_txt_path)
                    st.session_state.parsed_bundle = bundle
                    st.success("已成功解析本地 SPSS 输出结果！")
                else:
                    st.error(f"尚未检测到 {run_res.xml_path}，请先在 SPSS 中运行脚本。")

    with c2:
        st.subheader("直接回读 SPSS 输出文件 / 体验内置样例")
        xml_up = st.file_uploader("上传 OMS XML 文件", type=["xml"])
        txt_up = st.file_uploader("上传 PROCESS TXT 文件（可选）", type=["txt"])
        if st.button("解析上传的输出文件") and xml_up is not None:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".xml") as xf:
                xf.write(xml_up.getbuffer())
                bundle = parse_oms_xml_file(xf.name)
            if txt_up is not None:
                with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as tf:
                    tf.write(txt_up.getbuffer())
                    bundle.mediations = parse_process_txt_file(tf.name)
            st.session_state.parsed_bundle = bundle
            st.success("上传文件解析完成！")

        fix_dir = PROJECT_ROOT / "tests" / "fixtures"
        if (fix_dir / "sample_oms_output.xml").exists() and st.button("加载内置样例 OMS + PROCESS 输出"):
            bundle = parse_oms_xml_file(fix_dir / "sample_oms_output.xml")
            if (fix_dir / "process_partial_mediation.txt").exists():
                bundle.mediations = parse_process_txt_file(fix_dir / "process_partial_mediation.txt")
            st.session_state.parsed_bundle = bundle
            st.success("已加载内置样例解析结果，请前往 Step 5 预览并导出！")


def _step_5_export() -> None:
    st.header("Step 5：论文三线表、300 DPI 路径图与智能解读导出")
    bundle: ParsedAnalysisBundle | None = st.session_state.parsed_bundle
    if bundle is None:
        st.warning("尚无解析结果，请先在 Step 4 运行 SPSS 或加载输出文件。")
        return

    ds = st.session_state.dataset
    var_labels = ds.variable_labels if ds else {}

    if bundle.mediations:
        st.subheader("中介效应确定性判定结果")
        for idx, med in enumerate(bundle.mediations):
            if med.conclusion == MediationConclusion.SUPPRESSION_EFFECT:
                st.warning(med.warning_note or "检测到遮掩效应！")
            st.success(
                f"模型 {idx + 1}（{med.x} → {'/'.join(med.mediators)} → {med.y}）："
                f"**{med.conclusion_label_zh or med.conclusion.value}** | "
                f"间接效应 = {med.indirect_effect:.4f}, 95% BootCI [{med.boot_llci:.4f}, {med.boot_ulci:.4f}]"
            )

    with st.expander("🤖 AI 双视角结果解读（基于确定性 JSON，零数值幻觉）", expanded=False):
        if st.button("生成论文第四章学术描述 + 通俗结论"):
            try:
                llm = LLMClient.from_config(st.session_state.app_config)
                interp = llm.generate_result_interpretation(bundle, var_labels)
                unmatched = audit_narrative_numbers(interp.academic_text, bundle)
                st.session_state.interpretation = interp
                if unmatched:
                    st.warning(f"数值核验提示：以下数字未在原始 JSON 中精确匹配：{unmatched}")
            except Exception as exc:
                st.error(f"生成解读失败：{exc}")
        if st.session_state.interpretation is not None:
            st.markdown("**论文学术描述草稿：**")
            st.write(st.session_state.interpretation.academic_text)
            st.markdown("**通俗结论速览：**")
            st.info(st.session_state.interpretation.plain_summary)

    if st.button("📦 生成并打包全部论文交付物 (.docx + 300 DPI .png)", type="primary"):
        run_dir = (
            st.session_state.spss_run_result.run_dir
            if st.session_state.spss_run_result is not None
            else st.session_state.app_config.create_run_dir()
        )
        narrative = (
            st.session_state.interpretation.academic_text
            if st.session_state.interpretation is not None
            else None
        )
        docx_path = export_analysis_report_docx(
            bundle=bundle,
            output_path=run_dir / "spss_agent_report.docx",
            var_labels=var_labels,
            narrative_text=narrative,
        )
        plot_paths: list[Path] = []
        for idx, med in enumerate(bundle.mediations):
            p = plot_mediation_diagram(
                med,
                output_path=run_dir / f"mediation_path_{idx + 1}.png",
                var_labels=var_labels,
                dpi=300,
                save_svg=True,
            )
            plot_paths.append(p)
            st.image(str(p), caption=f"中介效应路径图 #{idx + 1} (300 DPI)")

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(docx_path, arcname=docx_path.name)
            for p in plot_paths:
                zf.write(p, arcname=p.name)
                if p.with_suffix(".svg").exists():
                    zf.write(p.with_suffix(".svg"), arcname=p.with_suffix(".svg").name)
            zf.writestr(
                "parsed_results.json",
                json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, indent=2),
            )
        st.download_button(
            "⬇️ 一键下载论文成果压缩包 (.zip)",
            data=zip_buf.getvalue(),
            file_name="spss_agent_deliverables.zip",
            mime="application/zip",
        )


def main() -> None:
    _init_state()
    _render_sidebar()
    step = st.session_state.current_step
    if step == 0:
        _step_1_import()
    elif step == 1:
        _step_2_clean_diagnose()
    elif step == 2:
        _step_3_analysis_config()
    elif step == 3:
        _step_4_run_spss()
    else:
        _step_5_export()


if __name__ == "__main__":
    main()
