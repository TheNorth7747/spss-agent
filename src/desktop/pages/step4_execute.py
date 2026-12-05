"""第 4 步：运行本地 SPSS 获取原版结果（支持全自动静默、半自动导出与离线样例回读）。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.config import PROJECT_ROOT
from src.core.parsers.oms_xml_parser import parse_oms_xml_file
from src.core.parsers.process_txt_parser import parse_process_txt_file
from src.core.spss_runner import SPSSRunResult, SPSSRunner
from src.desktop.state import AppSessionState
from src.desktop.workers import AsyncTaskWorker


class Step4ExecutePage(QWidget):
    """第 4 步页面：SPSS 双模式执行调度与输出产物解析。"""

    open_settings_requested = Signal()

    def __init__(self, state: AppSessionState, parent=None) -> None:
        super().__init__(parent)
        self.state = state
        self._worker: Optional[AsyncTaskWorker] = None

        root = QVBoxLayout(self)
        root.setSpacing(12)

        # 顶部环境状态条
        status_card = QFrame()
        status_card.setObjectName("Card")
        st_lay = QHBoxLayout(status_card)
        self.lbl_spss_badge = QLabel()
        self.btn_goto_settings = QPushButton("⚙️ 设置 SPSS 路径")
        self.btn_goto_settings.clicked.connect(self.open_settings_requested.emit)
        st_lay.addWidget(self.lbl_spss_badge, 1)
        st_lay.addWidget(self.btn_goto_settings)
        root.addWidget(status_card)

        # 双模式并排卡片
        modes_row = QHBoxLayout()

        # 模式 A：全自动静默执行
        box_a = QGroupBox("模式 A：一键自动调用本机 SPSS 运行")
        lay_a = QVBoxLayout(box_a)
        lbl_a = QLabel(
            "后台静默调用本地 IBM SPSS Statistics 执行完整脚本，自动保存原生 .spv 证据并回读全部统计结果。"
        )
        lbl_a.setWordWrap(True)
        lbl_a.setStyleSheet("color: #475569;")
        self.btn_run_auto = QPushButton("▶ 自动运行本机 SPSS")
        self.btn_run_auto.setObjectName("PrimaryBtn")
        self.btn_run_auto.clicked.connect(self._on_run_auto)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        lay_a.addWidget(lbl_a)
        lay_a.addStretch()
        lay_a.addWidget(self.progress_bar)
        lay_a.addWidget(self.btn_run_auto)
        modes_row.addWidget(box_a, 1)

        # 模式 B：半自动导出任务包
        box_b = QGroupBox("模式 B：导出半自动运行包（兼容任意 SPSS 版本）")
        lay_b = QVBoxLayout(box_b)
        lbl_b = QLabel(
            "一键打包清洗后数据与 .sps 语法；您在 SPSS 中点击【运行 -> 全部】后，回到本软件点检测即可自动排版。"
        )
        lbl_b.setWordWrap(True)
        lbl_b.setStyleSheet("color: #475569;")
        btn_b_row = QHBoxLayout()
        self.btn_export_bundle = QPushButton("📦 导出运行任务包")
        self.btn_export_bundle.clicked.connect(self._on_export_bundle)
        self.btn_open_dir = QPushButton("打开文件夹")
        self.btn_open_dir.setEnabled(False)
        self.btn_open_dir.clicked.connect(self._on_open_run_dir)
        self.btn_check_parse = QPushButton("🔍 检测输出并解析")
        self.btn_check_parse.setObjectName("SuccessBtn")
        self.btn_check_parse.setEnabled(False)
        self.btn_check_parse.clicked.connect(self._on_check_and_parse)
        btn_b_row.addWidget(self.btn_export_bundle)
        btn_b_row.addWidget(self.btn_open_dir)
        btn_b_row.addWidget(self.btn_check_parse)
        lay_b.addWidget(lbl_b)
        lay_b.addStretch()
        lay_b.addLayout(btn_b_row)
        modes_row.addWidget(box_b, 1)

        root.addLayout(modes_row)

        # 便捷回读与离线体验区
        manual_box = QGroupBox("直接回读已有 SPSS 输出文件 / 离线体验内置样例")
        m_lay = QVBoxLayout(manual_box)

        row_xml = QHBoxLayout()
        self.xml_path_edit = QLineEdit()
        self.xml_path_edit.setPlaceholderText("选择 OMS 导出的 .xml 文件路径…")
        btn_xml = QPushButton("浏览 XML…")
        btn_xml.clicked.connect(self._browse_xml)
        row_xml.addWidget(QLabel("OMS XML:"))
        row_xml.addWidget(self.xml_path_edit, 1)
        row_xml.addWidget(btn_xml)

        row_txt = QHBoxLayout()
        self.txt_path_edit = QLineEdit()
        self.txt_path_edit.setPlaceholderText("可选：选择 Hayes PROCESS 导出的 .txt 文件路径…")
        btn_txt = QPushButton("浏览 TXT…")
        btn_txt.clicked.connect(self._browse_txt)
        row_txt.addWidget(QLabel("PROCESS TXT:"))
        row_txt.addWidget(self.txt_path_edit, 1)
        row_txt.addWidget(btn_txt)

        act_row = QHBoxLayout()
        self.btn_parse_files = QPushButton("解析所选输出文件")
        self.btn_parse_files.clicked.connect(self._on_parse_manual_files)
        self.btn_load_sample_out = QPushButton("✨ 加载内置样例 SPSS 输出（直接体验第 5 步成果）")
        self.btn_load_sample_out.setObjectName("PrimaryBtn")
        self.btn_load_sample_out.clicked.connect(lambda: self.load_sample_outputs(silent=False))
        act_row.addWidget(self.btn_parse_files)
        act_row.addStretch()
        act_row.addWidget(self.btn_load_sample_out)

        m_lay.addLayout(row_xml)
        m_lay.addLayout(row_txt)
        m_lay.addLayout(act_row)
        root.addWidget(manual_box)

        # 运行日志与状态输出框
        self.log_box = QTextBrowser()
        self.log_box.setPlaceholderText("SPSS 运行日志与解析状态将显示在这里…")
        root.addWidget(self.log_box, 1)

        self.refresh_spss_badge()
        self.state.state_changed.connect(self._on_state_changed)

    def _on_state_changed(self, topic: str) -> None:
        if topic == "config_updated":
            self.refresh_spss_badge()

    def refresh_spss_badge(self) -> None:
        exe = self.state.config.spss_executable_path
        if exe and exe.exists():
            self.lbl_spss_badge.setText(f"✅ 已连接本机 SPSS：{exe}")
            self.lbl_spss_badge.setStyleSheet("color: #16A34A; font-weight: bold;")
        else:
            self.lbl_spss_badge.setText("⚠️ 尚未配置有效的本机 SPSS 路径（可使用右侧【模式 B】或【加载内置样例】）")
            self.lbl_spss_badge.setStyleSheet("color: #D97706; font-weight: bold;")

    def _active_df(self):
        if self.state.cleaned_df is not None:
            return self.state.cleaned_df
        if self.state.dataset is not None:
            return self.state.dataset.df
        return None

    def _on_run_auto(self) -> None:
        df = self._active_df()
        pipeline = self.state.pipeline_config
        if df is None or pipeline is None:
            QMessageBox.information(self, "提示", "请先在第 3 步点击【生成分析方案】。")
            return

        self.btn_run_auto.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.log_box.append("正在后台调用本地 SPSS 执行分析，请稍候…")

        ds = self.state.dataset
        v_lbls = ds.variable_labels if ds else {}
        val_lbls = ds.value_labels if ds else {}

        def _task() -> SPSSRunResult:
            runner = SPSSRunner(self.state.config)
            return runner.run_silent(df, pipeline, v_lbls, val_lbls)

        self._worker = AsyncTaskWorker(_task)
        self._worker.finished_ok.connect(self._on_auto_done)
        self._worker.failed.connect(self._on_auto_fail)
        self._worker.start()

    def _on_auto_done(self, res: SPSSRunResult) -> None:
        self.btn_run_auto.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.state.spss_run_result = res
        self.btn_open_dir.setEnabled(True)
        self.btn_check_parse.setEnabled(True)
        self.log_box.append(res.message)
        if res.process_missing_warning:
            self.log_box.append("⚠️ 提示：检测到 Hayes PROCESS 宏可能未安装或未加载，已保留温忠麟三步回归降级支持。")
        if res.outputs_ready.get("xml"):
            self._parse_from_paths(res.xml_path, res.process_txt_path if res.outputs_ready.get("process_txt") else None)

    def _on_auto_fail(self, err: str) -> None:
        self.btn_run_auto.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.log_box.append(f"❌ 执行异常：{err}")
        QMessageBox.warning(self, "执行失败", err)

    def _on_export_bundle(self) -> None:
        df = self._active_df()
        pipeline = self.state.pipeline_config
        if df is None or pipeline is None:
            QMessageBox.information(self, "提示", "请先在第 3 步点击【生成分析方案】。")
            return
        ds = self.state.dataset
        runner = SPSSRunner(self.state.config)
        res = runner.prepare_manual_bundle(
            df,
            pipeline,
            variable_labels=ds.variable_labels if ds else {},
            value_labels=ds.value_labels if ds else {},
        )
        self.state.spss_run_result = res
        self.btn_open_dir.setEnabled(True)
        self.btn_check_parse.setEnabled(True)
        self.log_box.append(f"📦 {res.message}")
        self.log_box.append(f"请在 SPSS 中打开 {res.syntax_path.name} 并点击【运行 -> 全部】，完成后点击【检测输出并解析】。")

    def _on_open_run_dir(self) -> None:
        res = self.state.spss_run_result
        if res and res.run_dir.exists() and hasattr(os, "startfile"):
            os.startfile(str(res.run_dir))

    def _on_check_and_parse(self) -> None:
        res = self.state.spss_run_result
        if res is None:
            return
        ready = SPSSRunner(self.state.config).check_outputs_ready(res.xml_path, res.process_txt_path)
        if not ready.get("xml"):
            QMessageBox.warning(self, "尚未就绪", f"未检测到输出文件：\n{res.xml_path}")
            return
        txt_path = res.process_txt_path if ready.get("process_txt") else None
        self._parse_from_paths(res.xml_path, txt_path)

    def _browse_xml(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "选择 OMS XML 文件", "", "XML 文件 (*.xml);;所有文件 (*.*)")
        if p:
            self.xml_path_edit.setText(p)

    def _browse_txt(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "选择 PROCESS TXT 文件", "", "文本文件 (*.txt);;所有文件 (*.*)")
        if p:
            self.txt_path_edit.setText(p)

    def _on_parse_manual_files(self) -> None:
        xml_p = self.xml_path_edit.text().strip()
        if not xml_p:
            QMessageBox.information(self, "提示", "请先选择 OMS XML 文件。")
            return
        txt_p = self.txt_path_edit.text().strip() or None
        self._parse_from_paths(Path(xml_p), Path(txt_p) if txt_p else None)

    def load_sample_outputs(self, silent: bool = False) -> bool:
        """加载内置样例 OMS XML 与 PROCESS TXT 用于离线体验或自动化验证。"""
        fix_dir = PROJECT_ROOT / "tests" / "fixtures"
        xml_path = fix_dir / "sample_oms_output.xml"
        txt_path = fix_dir / "process_partial_mediation.txt"
        if not xml_path.exists():
            if not silent:
                QMessageBox.warning(self, "文件缺失", f"未找到样例文件：{xml_path}")
            return False
        self.xml_path_edit.setText(str(xml_path))
        if txt_path.exists():
            self.txt_path_edit.setText(str(txt_path))
        return self._parse_from_paths(xml_path, txt_path if txt_path.exists() else None, silent=silent)

    def _parse_from_paths(
        self,
        xml_path: Path,
        txt_path: Optional[Path] = None,
        silent: bool = False,
    ) -> bool:
        try:
            bundle = parse_oms_xml_file(xml_path)
            if txt_path is not None and txt_path.exists():
                bundle.mediations = parse_process_txt_file(txt_path)
        except Exception as exc:
            self.log_box.append(f"❌ 解析失败：{exc}")
            if not silent:
                QMessageBox.critical(self, "解析失败", str(exc))
            return False

        self.state.parsed_bundle = bundle
        self.log_box.append(
            f"✅ 解析成功！包含："
            f"描述统计={'有' if bundle.descriptives else '无'} | "
            f"差异检验={len(bundle.differences)} 项 | "
            f"相关矩阵={len(bundle.correlations)} 项 | "
            f"回归模型={len(bundle.regressions)} 层 | "
            f"中介效应={len(bundle.mediations)} 项"
        )
        self.state.notify("results_parsed")
        return True
