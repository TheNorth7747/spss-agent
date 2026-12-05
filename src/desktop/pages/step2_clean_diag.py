"""第 2 步：废卷筛查规则设置与心理测量指标体检台。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.core.cleaner import clean_survey_data
from src.core.diagnostics import run_diagnostics
from src.desktop.state import AppSessionState
from src.schemas.cleaning import AttentionCheckRule, CleaningRuleConfig


def _make_kpi_card(title: str, default_val: str = "-") -> tuple[QFrame, QLabel]:
    card = QFrame()
    card.setObjectName("KpiCard")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(14, 10, 14, 10)
    lbl_val = QLabel(default_val)
    lbl_val.setObjectName("KpiValue")
    lbl_title = QLabel(title)
    lbl_title.setObjectName("KpiLabel")
    lay.addWidget(lbl_val)
    lay.addWidget(lbl_title)
    return card, lbl_val


class Step2CleanDiagPage(QWidget):
    """第 2 步页面：废卷筛查、反向计分、维度合成与信效度/分布诊断。"""

    def __init__(self, state: AppSessionState, parent=None) -> None:
        super().__init__(parent)
        self.state = state

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # 1. 废卷筛查规则卡片
        rule_box = QGroupBox("废卷筛查与缺失值处理规则")
        grid = QGridLayout(rule_box)
        grid.setSpacing(8)

        self.dur_combo = QComboBox()
        self.min_dur_spin = QDoubleSpinBox()
        self.min_dur_spin.setRange(0, 3600)
        self.min_dur_spin.setValue(30.0)
        self.min_dur_spin.setSuffix(" 秒")

        self.median_ratio_spin = QDoubleSpinBox()
        self.median_ratio_spin.setRange(0.0, 1.0)
        self.median_ratio_spin.setSingleStep(0.05)
        self.median_ratio_spin.setValue(0.0)

        self.consec_spin = QSpinBox()
        self.consec_spin.setRange(0, 100)
        self.consec_spin.setValue(8)
        self.chk_zero_var = QCheckBox("剔除全选同一选项的零方差废卷")
        self.chk_zero_var.setChecked(True)

        self.attn_combo = QComboBox()
        self.attn_ans_edit = QLineEdit("3")
        self.attn_ans_edit.setMaximumWidth(90)

        self.miss_spin = QDoubleSpinBox()
        self.miss_spin.setRange(0.0, 1.0)
        self.miss_spin.setSingleStep(0.05)
        self.miss_spin.setValue(0.20)
        self.impute_combo = QComboBox()
        self.impute_combo.addItem("不填补 (none)", "none")
        self.impute_combo.addItem("均值填补 (mean)", "mean")
        self.impute_combo.addItem("中位数填补 (median)", "median")
        self.impute_combo.addItem("众数填补 (mode)", "mode")

        grid.addWidget(QLabel("作答时长列:"), 0, 0)
        grid.addWidget(self.dur_combo, 0, 1)
        grid.addWidget(QLabel("最短作答时间:"), 0, 2)
        grid.addWidget(self.min_dur_spin, 0, 3)
        grid.addWidget(QLabel("低于中位数比例(0=关闭):"), 0, 4)
        grid.addWidget(self.median_ratio_spin, 0, 5)

        grid.addWidget(QLabel("直线连续相同阈值:"), 1, 0)
        grid.addWidget(self.consec_spin, 1, 1)
        grid.addWidget(self.chk_zero_var, 1, 2, 1, 2)
        grid.addWidget(QLabel("测谎题 / 正确答案:"), 1, 4)
        attn_row = QHBoxLayout()
        attn_row.addWidget(self.attn_combo, 1)
        attn_row.addWidget(self.attn_ans_edit)
        grid.addLayout(attn_row, 1, 5)

        grid.addWidget(QLabel("单人最大缺失比例:"), 2, 0)
        grid.addWidget(self.miss_spin, 2, 1)
        grid.addWidget(QLabel("少量缺失填补方式:"), 2, 2)
        grid.addWidget(self.impute_combo, 2, 3)

        self.btn_run = QPushButton("🚀 开始清洗并做量表体检")
        self.btn_run.setObjectName("PrimaryBtn")
        self.btn_run.clicked.connect(self.run_cleaning_and_diagnostics)
        grid.addWidget(self.btn_run, 2, 4, 1, 2)

        root.addWidget(rule_box)

        # 2. KPI 指标行
        kpi_row = QHBoxLayout()
        c1, self.lbl_total = _make_kpi_card("原始问卷份数")
        c2, self.lbl_valid = _make_kpi_card("清洗后有效样本")
        c3, self.lbl_removed = _make_kpi_card("累计剔除废卷")
        c4, self.lbl_kmo = _make_kpi_card("整体 KMO 效度")
        for c in (c1, c2, c3, c4):
            kpi_row.addWidget(c)
        root.addLayout(kpi_row)

        self.lbl_reasons = QLabel("剔除明细：尚未运行清洗")
        self.lbl_reasons.setStyleSheet("color: #475569; padding-left: 4px;")
        root.addWidget(self.lbl_reasons)

        # 3. 诊断结果 Tab
        self.tabs = QTabWidget()

        # Tab 1: 信度体检
        rel_tab = QWidget()
        rel_lay = QVBoxLayout(rel_tab)
        self.rel_table = QTableWidget(0, 6)
        self.rel_table.setHorizontalHeaderLabels(
            ["维度", "题项", "CITC", "删题后 α", "当前维度 α", "建议"]
        )
        self.rel_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.rel_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        rel_lay.addWidget(self.rel_table, 2)

        self.rel_advice = QTextBrowser()
        self.rel_advice.setMaximumHeight(110)
        rel_lay.addWidget(self.rel_advice, 1)

        self.btn_drop_bad = QPushButton("应用建议：剔除建议删除的低信度题项并重算")
        self.btn_drop_bad.clicked.connect(self.apply_delete_recommendations)
        rel_lay.addWidget(self.btn_drop_bad, 0, Qt.AlignmentFlag.AlignRight)
        self.tabs.addTab(rel_tab, "信度体检 (Cronbach's α & CITC)")

        # Tab 2: 效度与分布体检
        val_tab = QWidget()
        val_lay = QVBoxLayout(val_tab)
        self.lbl_bartlett = QLabel("Bartlett 球形检验：尚未计算")
        val_lay.addWidget(self.lbl_bartlett)

        self.dist_table = QTableWidget(0, 8)
        self.dist_table.setHorizontalHeaderLabels(
            ["维度变量", "有效 N", "均值 M", "标准差 SD", "偏度", "峰度", "3σ极端值", "IQR极端值"]
        )
        self.dist_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.dist_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        val_lay.addWidget(self.dist_table, 1)
        self.tabs.addTab(val_tab, "效度 (KMO/Bartlett) 与分布正态性")

        root.addWidget(self.tabs, 1)
        self.state.state_changed.connect(self._on_state_changed)

    def _on_state_changed(self, topic: str) -> None:
        if topic == "dataset_loaded":
            self.refresh_column_options()

    def refresh_column_options(self) -> None:
        ds = self.state.dataset
        self.dur_combo.clear()
        self.attn_combo.clear()
        self.dur_combo.addItem("(不使用)", None)
        self.attn_combo.addItem("(不使用)", None)
        if ds is None:
            return

        dur_idx = 0
        attn_idx = 0
        for idx, vm in enumerate(ds.mappings, start=1):
            label = f"{vm.spss_name} | {vm.original_name}"
            self.dur_combo.addItem(label, vm.spss_name)
            self.attn_combo.addItem(label, vm.spss_name)
            if "时长" in vm.original_name or "duration" in vm.original_name.lower():
                dur_idx = idx
            if "注意" in vm.original_name or "测谎" in vm.original_name or "请选" in vm.original_name:
                attn_idx = idx
        self.dur_combo.setCurrentIndex(dur_idx)
        self.attn_combo.setCurrentIndex(attn_idx)

    def run_cleaning_and_diagnostics(self, silent: bool = False) -> bool:
        ds = self.state.dataset
        if ds is None:
            if not silent:
                QMessageBox.information(self, "提示", "请先在第 1 步导入问卷数据。")
            return False

        dur_col = self.dur_combo.currentData()
        attn_col = self.attn_combo.currentData()
        attn_rules = (
            [AttentionCheckRule(column=attn_col, expected_value=self.attn_ans_edit.text().strip())]
            if attn_col
            else []
        )
        med_ratio = float(self.median_ratio_spin.value())

        rules = CleaningRuleConfig(
            duration_column=dur_col,
            min_duration_seconds=float(self.min_dur_spin.value()) if dur_col else None,
            min_duration_median_ratio=med_ratio if (dur_col and med_ratio > 0) else None,
            max_consecutive_same=int(self.consec_spin.value()) if self.consec_spin.value() >= 2 else None,
            drop_zero_variance=self.chk_zero_var.isChecked(),
            attention_checks=attn_rules,
            max_missing_ratio=float(self.miss_spin.value()),
            missing_imputation=self.impute_combo.currentData(),
            dimensions=list(self.state.dimensions),
            variable_mappings=list(ds.mappings),
        )

        cleaned_df, summary = clean_survey_data(ds.df, rules)
        diag = run_diagnostics(cleaned_df, list(self.state.dimensions))

        self.state.cleaning_rules = rules
        self.state.cleaned_df = cleaned_df
        self.state.cleaning_summary = summary
        self.state.diagnostics = diag
        self.state.reset_downstream(from_step=2)

        self._render_results()
        self.state.notify("cleaning_done")
        return True

    def apply_delete_recommendations(self) -> None:
        diag = self.state.diagnostics
        if diag is None or not diag.reliability:
            return
        to_drop: dict[str, set[str]] = {}
        for rel in diag.reliability:
            bad = {it.item for it in rel.items if it.suggest_delete}
            if bad:
                to_drop[rel.dimension] = bad
        if not to_drop:
            QMessageBox.information(self, "无需删题", "当前所有维度均无建议删除的题项。")
            return

        updated = []
        for d in self.state.dimensions:
            drop_set = to_drop.get(d.name, set())
            new_items = [it for it in d.items if it not in drop_set]
            new_rev = [it for it in d.reverse_items if it not in drop_set]
            if len(new_items) >= 2:
                updated.append(d.model_copy(update={"items": new_items, "reverse_items": new_rev}))
            else:
                updated.append(d)
        self.state.dimensions = updated
        self.run_cleaning_and_diagnostics(silent=True)

    def _render_results(self) -> None:
        summary = self.state.cleaning_summary
        diag = self.state.diagnostics
        if summary is not None:
            self.lbl_total.setText(str(summary.total_rows))
            self.lbl_valid.setText(str(summary.valid_rows))
            self.lbl_removed.setText(str(summary.removed_total))
            reason_zh = {
                "short_duration": "作答过短",
                "straight_lining": "直线作答",
                "zero_variance": "零方差",
                "attention_check": "测谎题错误",
                "high_missing": "缺失超限",
            }
            parts = [f"{reason_zh.get(k, k)}: {v}" for k, v in summary.removed_by_reason.items() if v > 0]
            self.lbl_reasons.setText("剔除原因明细：" + (" | ".join(parts) if parts else "无废卷被剔除"))

        if diag is None:
            return

        if diag.validity is not None:
            self.lbl_kmo.setText(f"{diag.validity.kmo:.3f}")
            ok_txt = "适合做因子/结构分析" if diag.validity.kmo >= 0.7 and diag.validity.bartlett_p < 0.05 else "建议核查题项相关性"
            self.lbl_bartlett.setText(
                f"KMO = {diag.validity.kmo:.3f} | Bartlett 球形检验 χ² = {diag.validity.bartlett_chi2:.2f}, "
                f"df = {diag.validity.bartlett_df}, p = {diag.validity.bartlett_p:.4g}（{ok_txt}）"
            )
        else:
            self.lbl_kmo.setText("-")
            self.lbl_bartlett.setText("提示：请先在第 1 步配置量表维度以计算 KMO 与 Bartlett 检验。")

        # 渲染信度表
        rows = []
        advice_lines = []
        for rel in diag.reliability:
            for it in rel.items:
                rows.append((rel, it))
            for rec in rel.recommendations:
                advice_lines.append(f"• {rec}")

        self.rel_table.setRowCount(len(rows))
        for r, (rel, it) in enumerate(rows):
            self.rel_table.setItem(r, 0, QTableWidgetItem(rel.label or rel.dimension))
            self.rel_table.setItem(r, 1, QTableWidgetItem(it.item))
            self.rel_table.setItem(r, 2, QTableWidgetItem(f"{it.citc:.3f}"))
            self.rel_table.setItem(r, 3, QTableWidgetItem(f"{it.alpha_if_deleted:.3f}"))
            self.rel_table.setItem(r, 4, QTableWidgetItem(f"{rel.cronbach_alpha:.3f}"))
            self.rel_table.setItem(r, 5, QTableWidgetItem("⚠️ 建议删除" if it.suggest_delete else "保留"))
        self.rel_advice.setPlainText("\n".join(advice_lines) if advice_lines else "尚未配置维度。")

        # 渲染分布表
        self.dist_table.setRowCount(len(diag.distributions))
        for r, d in enumerate(diag.distributions):
            vals = [
                d.variable,
                str(d.n_valid),
                f"{d.mean:.3f}",
                f"{d.std:.3f}",
                f"{d.skewness:.3f}",
                f"{d.kurtosis:.3f}",
                str(d.outlier_count_3sigma),
                str(d.outlier_count_iqr),
            ]
            for c, v in enumerate(vals):
                self.dist_table.setItem(r, c, QTableWidgetItem(v))
