"""第 3 步：选择五大统计分析方法并编译标准 SPSS 语法 (.sps)。"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.core.syntax_builder import SyntaxBuilder, validate_oms_balance
from src.desktop.state import AppSessionState
from src.desktop.workers import AsyncTaskWorker
from src.llm.client import LLMClient
from src.schemas.analysis import (
    AnalysisPipelineConfig,
    CorrelationConfig,
    DescriptivesConfig,
    DifferenceConfig,
    MediationConfig,
    RegressionConfig,
)


def _fill_checkable_list(widget: QListWidget, columns: list[str], checked: Optional[set[str]] = None) -> None:
    widget.clear()
    checked = checked or set()
    for col in columns:
        it = QListWidgetItem(col)
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(Qt.CheckState.Checked if col in checked else Qt.CheckState.Unchecked)
        widget.addItem(it)


def _get_checked(widget: QListWidget) -> list[str]:
    out: list[str] = []
    for i in range(widget.count()):
        it = widget.item(i)
        if it.checkState() == Qt.CheckState.Checked:
            out.append(it.text())
    return out


class Step3AnalysisPage(QWidget):
    """第 3 步页面：五大分析模块可视化配置、AI 自然语言规划与语法预览。"""

    def __init__(self, state: AppSessionState, parent=None) -> None:
        super().__init__(parent)
        self.state = state
        self._worker: Optional[AsyncTaskWorker] = None

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # 顶部 AI 自然语言助手栏
        ai_group = QGroupBox("🤖 用大白话告诉 AI 您想做什么分析（可选）")
        ai_row = QHBoxLayout(ai_group)
        self.nl_input = QLineEdit()
        self.nl_input.setPlaceholderText(
            "例如：统计性别分布和各量表均分，检验实验班和对照班后测差异，并检验学习动机通过自我效能感对心理健康的中介效应"
        )
        self.btn_nl_plan = QPushButton("AI 自动勾选分析方案")
        self.btn_nl_plan.clicked.connect(self._on_nl_plan)
        ai_row.addWidget(self.nl_input, 1)
        ai_row.addWidget(self.btn_nl_plan)
        root.addWidget(ai_group)

        # 五大分析模块选项卡
        self.tabs = QTabWidget()

        # Tab 1: 描述统计
        t1 = QWidget()
        t1_lay = QHBoxLayout(t1)
        self.list_cat = QListWidget()
        self.list_cont = QListWidget()
        b1, b2 = QVBoxLayout(), QVBoxLayout()
        b1.addWidget(QLabel("分类人口学变量（计算人数与百分比）："))
        b1.addWidget(self.list_cat)
        b2.addWidget(QLabel("连续量表/维度变量（计算均值 M 与标准差 SD）："))
        b2.addWidget(self.list_cont)
        t1_lay.addLayout(b1, 1)
        t1_lay.addLayout(b2, 1)
        self.tabs.addTab(t1, "1. 样本表征 (描述统计)")

        # Tab 2: 差异检验
        t2 = QWidget()
        t2_lay = QVBoxLayout(t2)
        self.chk_diff = QCheckBox("启用差异检验（验证教学方法是否有效 / 群体差异）")
        t2_lay.addWidget(self.chk_diff)
        f2 = QFormLayout()
        self.diff_type = QComboBox()
        self.diff_type.addItem("独立样本 T 检验（如实验班 vs 对照班）", "independent_t")
        self.diff_type.addItem("单因素方差分析 ONEWAY（三组及以上）", "oneway_anova")
        self.diff_type.addItem("协方差分析 ANCOVA（控制前测分数比较后测）", "ancova")
        self.diff_group = QComboBox()
        self.list_diff_deps = QListWidget()
        self.list_diff_covs = QListWidget()
        f2.addRow("检验方法:", self.diff_type)
        f2.addRow("分组变量:", self.diff_group)
        f2.addRow("因变量（多选）:", self.list_diff_deps)
        f2.addRow("协变量（仅 ANCOVA）:", self.list_diff_covs)
        t2_lay.addLayout(f2)
        self.tabs.addTab(t2, "2. 差异检验 (T/ANOVA/ANCOVA)")

        # Tab 3: 相关分析
        t3 = QWidget()
        t3_lay = QVBoxLayout(t3)
        self.corr_method = QComboBox()
        self.corr_method.addItem("Pearson 相关（正态连续变量推荐）", "pearson")
        self.corr_method.addItem("Spearman 秩相关（非正态/等级变量）", "spearman")
        self.list_corr = QListWidget()
        t3_lay.addWidget(QLabel("相关计算方法："))
        t3_lay.addWidget(self.corr_method)
        t3_lay.addWidget(QLabel("勾选参与两两相关的核心变量（至少 2 个）："))
        t3_lay.addWidget(self.list_corr, 1)
        self.tabs.addTab(t3, "3. 相关分析")

        # Tab 4: 分层回归
        t4 = QWidget()
        t4_lay = QVBoxLayout(t4)
        self.chk_reg = QCheckBox("启用分层/多元线性回归（含 VIF 共线性诊断）")
        t4_lay.addWidget(self.chk_reg)
        f4 = QFormLayout()
        self.reg_dep = QComboBox()
        self.list_reg_preds = QListWidget()
        f4.addRow("因变量 Y:", self.reg_dep)
        f4.addRow("预测自变量:", self.list_reg_preds)
        t4_lay.addLayout(f4)
        self.tabs.addTab(t4, "4. 回归分析")

        # Tab 5: 中介效应
        t5 = QWidget()
        t5_lay = QVBoxLayout(t5)
        self.chk_med = QCheckBox("启用中介效应检验（温忠麟三步法 + Hayes PROCESS Model 4）")
        t5_lay.addWidget(self.chk_med)
        f5 = QFormLayout()
        self.med_x = QComboBox()
        self.med_y = QComboBox()
        self.list_med_m = QListWidget()
        self.list_med_m.setMaximumHeight(95)
        self.list_med_cov = QListWidget()
        self.list_med_cov.setMaximumHeight(85)
        self.med_x_type = QComboBox()
        self.med_x_type.addItem("连续自变量 (continuous)", "continuous")
        self.med_x_type.addItem("二分类自变量 (binary)", "binary")
        self.med_x_type.addItem("多分类自变量 (自动注入 /mcx=1)", "multicategorical")
        self.chk_med_std = QCheckBox("标准化连续变量（自动保护分类 X 不被标准化）")
        self.med_boot = QSpinBox()
        self.med_boot.setRange(500, 20000)
        self.med_boot.setSingleStep(500)
        self.med_boot.setValue(5000)

        f5.addRow("自变量 X:", self.med_x)
        f5.addRow("中介变量 M（搭桥，支持多选）:", self.list_med_m)
        f5.addRow("因变量 Y（结果）:", self.med_y)
        f5.addRow("控制变量 / 协变量:", self.list_med_cov)
        f5.addRow("自变量 X 类型:", self.med_x_type)
        f5.addRow("Bootstrap 次数:", self.med_boot)
        f5.addRow("", self.chk_med_std)
        t5_lay.addLayout(f5)
        self.tabs.addTab(t5, "5. 中介效应 (PROCESS Model 4)")

        root.addWidget(self.tabs, 1)

        # 底部编译按钮与高级语法抽屉
        compile_row = QHBoxLayout()
        self.lbl_oms_status = QLabel("尚未生成 SPSS 分析方案")
        self.lbl_oms_status.setStyleSheet("color: #64748B;")
        self.btn_toggle_syntax = QPushButton("高级：展开/收起 SPSS 语法预览")
        self.btn_toggle_syntax.setCheckable(True)
        self.btn_toggle_syntax.toggled.connect(self._toggle_syntax_box)
        self.btn_compile = QPushButton("🔧 生成分析方案（编译 .sps 语法）")
        self.btn_compile.setObjectName("PrimaryBtn")
        self.btn_compile.clicked.connect(lambda: self.compile_pipeline(silent=False))
        compile_row.addWidget(self.lbl_oms_status, 1)
        compile_row.addWidget(self.btn_toggle_syntax)
        compile_row.addWidget(self.btn_compile)
        root.addLayout(compile_row)

        self.syntax_preview = QPlainTextEdit()
        self.syntax_preview.setReadOnly(True)
        self.syntax_preview.setMaximumHeight(160)
        self.syntax_preview.setVisible(False)
        root.addWidget(self.syntax_preview)

        self.state.state_changed.connect(self._on_state_changed)

    def _on_state_changed(self, topic: str) -> None:
        if topic in {"dataset_loaded", "dimensions_updated", "cleaning_done"}:
            self.refresh_variables()

    def _toggle_syntax_box(self, checked: bool) -> None:
        self.syntax_preview.setVisible(checked)

    def _current_columns(self) -> list[str]:
        if self.state.cleaned_df is not None:
            return list(self.state.cleaned_df.columns)
        if self.state.dataset is not None:
            cols = list(self.state.dataset.df.columns)
            for d in self.state.dimensions:
                if d.name not in cols:
                    cols.append(d.name)
            return cols
        return []

    def refresh_variables(self) -> None:
        cols = self._current_columns()
        _fill_checkable_list(self.list_cat, cols)
        _fill_checkable_list(self.list_cont, cols)
        _fill_checkable_list(self.list_diff_deps, cols)
        _fill_checkable_list(self.list_diff_covs, cols)
        _fill_checkable_list(self.list_corr, cols)
        _fill_checkable_list(self.list_reg_preds, cols)
        _fill_checkable_list(self.list_med_m, cols)
        _fill_checkable_list(self.list_med_cov, cols)

        for cb in (self.diff_group, self.reg_dep, self.med_x, self.med_y):
            cb.clear()
            cb.addItems(cols)

    def apply_pipeline_to_ui(self, cfg: AnalysisPipelineConfig) -> None:
        """将 AnalysisPipelineConfig 同步回 UI 控件（供 AI 规划或测试预设使用）。"""
        cols = self._current_columns()
        if cfg.descriptives:
            _fill_checkable_list(self.list_cat, cols, set(cfg.descriptives.categorical_vars))
            _fill_checkable_list(self.list_cont, cols, set(cfg.descriptives.continuous_vars))
        if cfg.differences:
            d = cfg.differences[0]
            self.chk_diff.setChecked(True)
            idx = self.diff_type.findData(d.test_type)
            if idx >= 0:
                self.diff_type.setCurrentIndex(idx)
            if d.group_var:
                self.diff_group.setCurrentText(d.group_var)
            _fill_checkable_list(self.list_diff_deps, cols, set(d.dependent_vars))
            _fill_checkable_list(self.list_diff_covs, cols, set(d.covariates))
        if cfg.correlations:
            c = cfg.correlations[0]
            idx = self.corr_method.findData(c.method)
            if idx >= 0:
                self.corr_method.setCurrentIndex(idx)
            _fill_checkable_list(self.list_corr, cols, set(c.variables))
        if cfg.regressions:
            r = cfg.regressions[0]
            self.chk_reg.setChecked(True)
            self.reg_dep.setCurrentText(r.dependent_var)
            all_preds = {p for blk in r.blocks for p in blk}
            _fill_checkable_list(self.list_reg_preds, cols, all_preds)
        if cfg.mediations:
            m = cfg.mediations[0]
            self.chk_med.setChecked(True)
            self.med_x.setCurrentText(m.x)
            self.med_y.setCurrentText(m.y)
            _fill_checkable_list(self.list_med_m, cols, set(m.mediators))
            _fill_checkable_list(self.list_med_cov, cols, set(m.covariates))
            idx = self.med_x_type.findData(m.x_type)
            if idx >= 0:
                self.med_x_type.setCurrentIndex(idx)
            self.chk_med_std.setChecked(m.standardize_continuous)
            self.med_boot.setValue(m.bootstrap_samples)

    def compile_pipeline(self, silent: bool = False) -> bool:
        """收集 UI 配置并编译为合法 SPSS 语法，校验 OMS 闭合。"""
        cat_vars = _get_checked(self.list_cat)
        cont_vars = _get_checked(self.list_cont)
        desc_cfg = (
            DescriptivesConfig(categorical_vars=cat_vars, continuous_vars=cont_vars)
            if (cat_vars or cont_vars)
            else None
        )

        diffs = []
        if self.chk_diff.isChecked():
            deps = _get_checked(self.list_diff_deps)
            if deps:
                ttype = self.diff_type.currentData()
                covs = _get_checked(self.list_diff_covs) if ttype == "ancova" else []
                diffs.append(
                    DifferenceConfig(
                        test_type=ttype,
                        group_var=self.diff_group.currentText(),
                        dependent_vars=deps,
                        covariates=covs,
                    )
                )

        corrs = []
        corr_vars = _get_checked(self.list_corr)
        if len(corr_vars) >= 2:
            corrs.append(CorrelationConfig(variables=corr_vars, method=self.corr_method.currentData()))

        regs = []
        if self.chk_reg.isChecked():
            preds = _get_checked(self.list_reg_preds)
            if preds:
                regs.append(RegressionConfig(dependent_var=self.reg_dep.currentText(), blocks=[preds]))

        meds = []
        if self.chk_med.isChecked():
            m_vars = _get_checked(self.list_med_m)
            if m_vars:
                x_type = self.med_x_type.currentData()
                meds.append(
                    MediationConfig(
                        x=self.med_x.currentText(),
                        mediators=m_vars,
                        y=self.med_y.currentText(),
                        covariates=_get_checked(self.list_med_cov),
                        x_type=x_type,
                        x_is_multicategorical=(x_type == "multicategorical"),
                        standardize_continuous=self.chk_med_std.isChecked(),
                        bootstrap_samples=int(self.med_boot.value()),
                    )
                )

        pipeline = AnalysisPipelineConfig(
            cleaning=self.state.cleaning_rules,
            descriptives=desc_cfg,
            differences=diffs,
            correlations=corrs,
            regressions=regs,
            mediations=meds,
            process_macro_path=(
                str(self.state.config.process_macro_path)
                if self.state.config.process_macro_path
                else None
            ),
        )

        try:
            builder = SyntaxBuilder(self.state.config.templates_dir)
            syntax = builder.build_pipeline_syntax(pipeline)
            balanced, errs = validate_oms_balance(syntax)
        except Exception as exc:
            if not silent:
                QMessageBox.warning(self, "配置校验失败", str(exc))
            return False

        if not balanced:
            if not silent:
                QMessageBox.warning(self, "OMS 语法校验异常", "\n".join(errs))
            return False

        self.state.pipeline_config = pipeline
        self.state.generated_syntax = syntax
        self.syntax_preview.setPlainText(syntax)
        self.lbl_oms_status.setText("✅ 分析方案已就绪（SPSS 语法与双轨 OMS 闭合校验通过）")
        self.lbl_oms_status.setStyleSheet("color: #16A34A; font-weight: bold;")
        self.state.notify("pipeline_compiled")
        return True

    def _on_nl_plan(self) -> None:
        req = self.nl_input.text().strip()
        if not req:
            QMessageBox.information(self, "提示", "请先输入您的分析需求。")
            return
        cols = self._current_columns()
        if not cols:
            QMessageBox.information(self, "提示", "请先导入问卷数据。")
            return
        self.btn_nl_plan.setEnabled(False)
        self.btn_nl_plan.setText("AI 规划中…")

        ds = self.state.dataset
        avail = [
            {"spss_name": c, "label": ds.variable_labels.get(c, c) if ds else c}
            for c in cols
        ]

        def _task():
            client = LLMClient.from_config(self.state.config)
            return client.plan_analysis_from_nl(avail, req)

        self._worker = AsyncTaskWorker(_task)
        self._worker.finished_ok.connect(self._on_nl_done)
        self._worker.failed.connect(self._on_nl_fail)
        self._worker.start()

    def _on_nl_done(self, cfg: AnalysisPipelineConfig) -> None:
        self.btn_nl_plan.setEnabled(True)
        self.btn_nl_plan.setText("AI 自动勾选分析方案")
        self.apply_pipeline_to_ui(cfg)
        self.compile_pipeline(silent=True)

    def _on_nl_fail(self, err: str) -> None:
        self.btn_nl_plan.setEnabled(True)
        self.btn_nl_plan.setText("AI 自动勾选分析方案")
        QMessageBox.warning(self, "AI 规划失败", str(err))
