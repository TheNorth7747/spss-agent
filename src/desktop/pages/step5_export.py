"""第 5 步：论文三线表、300 DPI 中介路径图与双视角解读导出。"""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.desktop.state import AppSessionState
from src.desktop.workers import AsyncTaskWorker
from src.exporters.docx_tables import export_analysis_report_docx, format_sig_stars
from src.exporters.mediation_plot import plot_mediation_diagram
from src.llm.client import LLMClient, audit_narrative_numbers
from src.schemas.results import MediationConclusion


class Step5ExportPage(QWidget):
    """第 5 步页面：确定性结论横幅、三线表/路径图/解读预览与一键导出。"""

    def __init__(self, state: AppSessionState, parent=None) -> None:
        super().__init__(parent)
        self.state = state
        self._worker: Optional[AsyncTaskWorker] = None
        self._preview_png_path: Optional[Path] = None
        self._last_docx_path: Optional[Path] = None

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # 1. 顶部中介效应结论横幅
        self.banner_frame = QFrame()
        self.banner_frame.setObjectName("BannerNeutral")
        b_lay = QVBoxLayout(self.banner_frame)
        self.lbl_banner_title = QLabel("尚未解析统计结果，请先完成第 4 步。")
        self.lbl_banner_title.setStyleSheet("font-size: 14px; font-weight: bold;")
        self.lbl_banner_detail = QLabel("")
        self.lbl_banner_detail.setWordWrap(True)
        b_lay.addWidget(self.lbl_banner_title)
        b_lay.addWidget(self.lbl_banner_detail)
        root.addWidget(self.banner_frame)

        # 2. 成果预览三标签页
        self.tabs = QTabWidget()

        # Tab 1: 三线表核心结果预览
        t_table = QWidget()
        t_lay = QVBoxLayout(t_table)
        self.summary_table = QTableWidget(0, 5)
        self.summary_table.setHorizontalHeaderLabels(["分析模块", "指标/变量", "主要统计量", "p 值 / 95% CI", "结论/效应量"])
        self.summary_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.summary_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.summary_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        t_lay.addWidget(self.summary_table)
        self.tabs.addTab(t_table, "📋 论文三线表数据预览")

        # Tab 2: 300 DPI 中介路径图预览
        t_plot = QWidget()
        p_lay = QVBoxLayout(t_plot)
        self.lbl_plot_img = QLabel("暂无中介效应路径图（需包含 PROCESS 中介结果）")
        self.lbl_plot_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_plot_img.setMinimumHeight(300)
        self.lbl_plot_img.setStyleSheet("background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px;")
        p_lay.addWidget(self.lbl_plot_img, 1)
        self.tabs.addTab(t_plot, "📈 300 DPI 中介路径图预览")

        # Tab 3: AI 双视角论文解读
        t_ai = QWidget()
        ai_lay = QVBoxLayout(t_ai)
        ai_top = QHBoxLayout()
        self.btn_gen_ai = QPushButton("🤖 生成论文第四章学术描述 + 通俗结论")
        self.btn_gen_ai.setObjectName("PrimaryBtn")
        self.btn_gen_ai.clicked.connect(self._on_gen_interpretation)
        self.btn_copy_ai = QPushButton("复制学术描述")
        self.btn_copy_ai.clicked.connect(self._on_copy_academic)
        ai_top.addWidget(self.btn_gen_ai)
        ai_top.addWidget(self.btn_copy_ai)
        ai_top.addStretch()
        ai_lay.addLayout(ai_top)

        self.lbl_audit = QLabel("提示：AI 仅基于精确统计 JSON 撰写文案，不参与任何数值计算。")
        self.lbl_audit.setStyleSheet("color: #64748B;")
        ai_lay.addWidget(self.lbl_audit)

        self.ai_browser = QTextBrowser()
        ai_lay.addWidget(self.ai_browser, 1)
        self.tabs.addTab(t_ai, "📝 AI 双视角论文解读")

        root.addWidget(self.tabs, 1)

        # 3. 底部导出操作栏
        exp_row = QHBoxLayout()
        self.btn_export_docx = QPushButton("📄 导出 Word 三线表 (.docx)")
        self.btn_export_docx.clicked.connect(self._on_export_docx_dialog)

        self.btn_export_plot = QPushButton("🖼️ 保存 300 DPI 路径图 (.png)")
        self.btn_export_plot.clicked.connect(self._on_export_plot_dialog)

        self.btn_export_zip = QPushButton("📦 一键打包导出全套成果 (.zip)")
        self.btn_export_zip.setObjectName("SuccessBtn")
        self.btn_export_zip.clicked.connect(self._on_export_zip_dialog)

        self.btn_open_out_dir = QPushButton("打开输出文件夹")
        self.btn_open_out_dir.setEnabled(False)
        self.btn_open_out_dir.clicked.connect(self._on_open_export_dir)

        exp_row.addWidget(self.btn_export_docx)
        exp_row.addWidget(self.btn_export_plot)
        exp_row.addStretch()
        exp_row.addWidget(self.btn_open_out_dir)
        exp_row.addWidget(self.btn_export_zip)
        root.addLayout(exp_row)

        self.state.state_changed.connect(self._on_state_changed)

    def _on_state_changed(self, topic: str) -> None:
        if topic == "results_parsed":
            self.refresh_preview()

    def _var_labels(self) -> dict[str, str]:
        return self.state.dataset.variable_labels if self.state.dataset else {}

    def refresh_preview(self) -> None:
        bundle = self.state.parsed_bundle
        if bundle is None:
            return

        # 1. 更新横幅
        if bundle.mediations:
            med = bundle.mediations[0]
            conc_zh = med.conclusion_label_zh or med.conclusion.value
            if med.conclusion == MediationConclusion.PARTIAL_MEDIATION:
                self.banner_frame.setObjectName("BannerSuccess")
            elif med.conclusion == MediationConclusion.FULL_MEDIATION:
                self.banner_frame.setObjectName("BannerInfo")
            elif med.conclusion == MediationConclusion.SUPPRESSION_EFFECT:
                self.banner_frame.setObjectName("BannerWarning")
            else:
                self.banner_frame.setObjectName("BannerNeutral")
            self.banner_frame.style().unpolish(self.banner_frame)
            self.banner_frame.style().polish(self.banner_frame)

            self.lbl_banner_title.setText(
                f"中介效应判定结论：{conc_zh}（{med.x} → {'/'.join(med.mediators)} → {med.y}）"
            )
            ratio_info = (
                f" | 中介效应占比 = {med.effect_ratio_pct:.2f}%"
                if med.effect_ratio_pct is not None
                else (
                    f" | |ab / c'| = {med.suppression_ratio_pct:.2f}%"
                    if med.suppression_ratio_pct is not None
                    else ""
                )
            )
            detail = (
                f"总效应 c = {med.c:.4f} | 直接效应 c' = {med.c_prime:.4f} | "
                f"间接效应 ab = {med.indirect_effect:.4f} | "
                f"95% BootCI [{med.boot_llci:.4f}, {med.boot_ulci:.4f}]{ratio_info}"
            )
            if med.warning_note:
                detail += f"\n⚠️ {med.warning_note}"
            self.lbl_banner_detail.setText(detail)
        else:
            self.banner_frame.setObjectName("BannerInfo")
            self.banner_frame.style().unpolish(self.banner_frame)
            self.banner_frame.style().polish(self.banner_frame)
            self.lbl_banner_title.setText("✅ SPSS 原生统计表已解析就绪")
            self.lbl_banner_detail.setText("可在下方预览核心指标，并导出规范的 Word 三线表报告。")

        # 2. 填充汇总表
        rows: list[tuple[str, str, str, str, str]] = []
        if bundle.descriptives:
            for d in bundle.descriptives.descriptives:
                rows.append(("描述统计", d.variable, f"M={d.mean:.3f}, SD={d.sd:.3f}", f"N={d.n}", f"[{d.min_val}, {d.max_val}]"))
        for df_t in bundle.differences:
            eff = f"{df_t.effect_size_name}={df_t.effect_size:.3f}" if df_t.effect_size is not None else "-"
            rows.append(("差异检验", df_t.dependent_var, f"{df_t.statistic_name}={df_t.statistic:.3f}{format_sig_stars(df_t.p_value)}", f"p={df_t.p_value:.4f}", eff))
        for cm in bundle.correlations:
            for cell in cm.cells:
                if cell.var_x != cell.var_y:
                    rows.append(("相关分析", f"{cell.var_x} × {cell.var_y}", f"r={cell.r:.3f}{format_sig_stars(cell.p_value)}", f"p={cell.p_value:.4f}" if cell.p_value is not None else "-", cm.method))
        for rm in bundle.regressions:
            rows.append(("分层回归", f"模型 {rm.model_index} ({rm.dependent_var})", f"R²={rm.r_squared:.3f}", f"F={rm.f_value:.3f}" if rm.f_value is not None else "-", f"ΔR²={rm.delta_r_squared:.3f}" if rm.delta_r_squared is not None else "-"))
        for med in bundle.mediations:
            rows.append(("中介效应", f"{med.x}→{'/'.join(med.mediators)}→{med.y}", f"ab={med.indirect_effect:.4f}", f"[{med.boot_llci:.4f}, {med.boot_ulci:.4f}]", med.conclusion_label_zh or med.conclusion.value))

        self.summary_table.setRowCount(len(rows))
        for r, item in enumerate(rows):
            for c, val in enumerate(item):
                self.summary_table.setItem(r, c, QTableWidgetItem(val))

        # 3. 渲染 300 DPI 中介路径图预览
        if bundle.mediations:
            run_dir = (
                self.state.spss_run_result.run_dir
                if self.state.spss_run_result is not None
                else self.state.config.create_run_dir("preview")
            )
            png_path = run_dir / "mediation_preview.png"
            plot_mediation_diagram(
                bundle.mediations[0],
                output_path=png_path,
                var_labels=self._var_labels(),
                dpi=300,
                save_svg=False,
            )
            self._preview_png_path = png_path
            pix = QPixmap(str(png_path))
            if not pix.isNull():
                self.lbl_plot_img.setPixmap(
                    pix.scaled(760, 420, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
        else:
            self._preview_png_path = None
            self.lbl_plot_img.setText("当前分析结果不包含中介效应模型。")

    def export_all_to_dir(self, target_dir: Path) -> dict[str, Path]:
        """将 Word 三线表、300 DPI 中介路径图（PNG+SVG）、JSON 与 ZIP 导出到指定目录。"""
        bundle = self.state.parsed_bundle
        if bundle is None:
            raise ValueError("尚未解析任何统计结果")

        target_dir.mkdir(parents=True, exist_ok=True)
        narrative = (
            self.state.interpretation.academic_text
            if self.state.interpretation is not None
            else None
        )
        docx_path = export_analysis_report_docx(
            bundle=bundle,
            output_path=target_dir / "spss_agent_report.docx",
            var_labels=self._var_labels(),
            narrative_text=narrative,
        )

        plots: list[Path] = []
        for idx, med in enumerate(bundle.mediations):
            p = plot_mediation_diagram(
                med,
                output_path=target_dir / f"mediation_path_{idx + 1}.png",
                var_labels=self._var_labels(),
                dpi=300,
                save_svg=True,
            )
            plots.append(p)

        zip_path = target_dir / "spss_agent_deliverables.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(docx_path, arcname=docx_path.name)
            for p in plots:
                zf.write(p, arcname=p.name)
                if p.with_suffix(".svg").exists():
                    zf.write(p.with_suffix(".svg"), arcname=p.with_suffix(".svg").name)
            zf.writestr(
                "parsed_results.json",
                json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, indent=2),
            )

        self._last_docx_path = docx_path
        self.state.last_export_dir = target_dir
        self.btn_open_out_dir.setEnabled(True)
        return {"docx": docx_path, "zip": zip_path, "plot": plots[0] if plots else docx_path}

    def _on_export_docx_dialog(self) -> None:
        if self.state.parsed_bundle is None:
            QMessageBox.information(self, "提示", "请先在第 4 步解析 SPSS 输出。")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "保存 Word 三线表报告", "spss_agent_report.docx", "Word 文档 (*.docx)"
        )
        if not path:
            return
        narrative = self.state.interpretation.academic_text if self.state.interpretation else None
        out = export_analysis_report_docx(
            self.state.parsed_bundle,
            output_path=path,
            var_labels=self._var_labels(),
            narrative_text=narrative,
        )
        self.state.last_export_dir = out.parent
        self.btn_open_out_dir.setEnabled(True)
        QMessageBox.information(self, "导出成功", f"已保存 Word 三线表报告：\n{out}")

    def _on_export_plot_dialog(self) -> None:
        bundle = self.state.parsed_bundle
        if bundle is None or not bundle.mediations:
            QMessageBox.information(self, "提示", "当前没有可导出的中介效应路径图。")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "保存 300 DPI 中介路径图", "mediation_path.png", "PNG 图片 (*.png)"
        )
        if not path:
            return
        out = plot_mediation_diagram(
            bundle.mediations[0],
            output_path=path,
            var_labels=self._var_labels(),
            dpi=300,
            save_svg=True,
        )
        self.state.last_export_dir = out.parent
        self.btn_open_out_dir.setEnabled(True)
        QMessageBox.information(self, "导出成功", f"已保存 300 DPI 路径图（含 .svg 矢量图）：\n{out}")

    def _on_export_zip_dialog(self) -> None:
        if self.state.parsed_bundle is None:
            QMessageBox.information(self, "提示", "请先在第 4 步解析 SPSS 输出。")
            return
        folder = QFileDialog.getExistingDirectory(self, "选择导出文件夹")
        if not folder:
            return
        res = self.export_all_to_dir(Path(folder))
        QMessageBox.information(
            self,
            "打包完成",
            f"全部成果已导出至：\n{folder}\n\n• Word 报告：{res['docx'].name}\n• 成果压缩包：{res['zip'].name}",
        )

    def _on_open_export_dir(self) -> None:
        d = self.state.last_export_dir
        if d and d.exists() and hasattr(os, "startfile"):
            os.startfile(str(d))

    def _on_gen_interpretation(self) -> None:
        bundle = self.state.parsed_bundle
        if bundle is None:
            QMessageBox.information(self, "提示", "请先解析统计结果。")
            return
        self.btn_gen_ai.setEnabled(False)
        self.btn_gen_ai.setText("AI 撰写中…")

        def _task():
            client = LLMClient.from_config(self.state.config)
            return client.generate_result_interpretation(bundle, self._var_labels())

        self._worker = AsyncTaskWorker(_task)
        self._worker.finished_ok.connect(self._on_ai_done)
        self._worker.failed.connect(self._on_ai_fail)
        self._worker.start()

    def _on_ai_done(self, interp) -> None:
        self.btn_gen_ai.setEnabled(True)
        self.btn_gen_ai.setText("🤖 生成论文第四章学术描述 + 通俗结论")
        self.state.interpretation = interp
        unmatched = audit_narrative_numbers(interp.academic_text, self.state.parsed_bundle)
        if unmatched:
            self.lbl_audit.setText(f"⚠️ 数值核验提示：以下数字未在原始 JSON 精确匹配：{unmatched}")
            self.lbl_audit.setStyleSheet("color: #D97706;")
        else:
            self.lbl_audit.setText("✅ 数值一致性核验通过：文中全部统计数值均严格源自 SPSS 确定性结果。")
            self.lbl_audit.setStyleSheet("color: #16A34A;")
        self.ai_browser.setPlainText(
            f"【论文第四章学术描述】\n{interp.academic_text}\n\n"
            f"【研究者通俗结论速览】\n{interp.plain_summary}"
        )

    def _on_ai_fail(self, err: str) -> None:
        self.btn_gen_ai.setEnabled(True)
        self.btn_gen_ai.setText("🤖 生成论文第四章学术描述 + 通俗结论")
        QMessageBox.warning(self, "生成失败", str(err))

    def _on_copy_academic(self) -> None:
        if self.state.interpretation:
            QApplication.clipboard().setText(self.state.interpretation.academic_text)
            QMessageBox.information(self, "已复制", "已将论文学术描述复制到剪贴板。")
