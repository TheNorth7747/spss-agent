"""环境与大模型图形化设置弹窗（支持自动扫描本机 SPSS 与持久化写入 .env）。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from src.config import AppConfig
from src.desktop.settings_store import discover_spss_executables, save_env_config


class SettingsDialog(QDialog):
    """可视化配置本机 SPSS 路径、PROCESS 宏路径与大模型接口。"""

    def __init__(
        self,
        config: AppConfig,
        parent=None,
        env_path: Optional[Path] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("环境与 AI 助手设置")
        self.resize(620, 420)
        self._config = config
        self._env_path = env_path

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # 1. 本地 SPSS 与 PROCESS 设置
        spss_group = QGroupBox("本地 IBM SPSS Statistics 环境")
        spss_form = QFormLayout(spss_group)
        spss_form.setSpacing(10)

        spss_row = QHBoxLayout()
        self.spss_edit = QLineEdit(str(config.spss_executable_path or ""))
        self.spss_edit.setPlaceholderText(r"例如：C:\Program Files\IBM\SPSS Statistics\stats.exe")
        btn_scan = QPushButton("自动扫描")
        btn_scan.clicked.connect(self._on_scan_spss)
        btn_browse_spss = QPushButton("浏览…")
        btn_browse_spss.clicked.connect(self._on_browse_spss)
        spss_row.addWidget(self.spss_edit, 1)
        spss_row.addWidget(btn_scan)
        spss_row.addWidget(btn_browse_spss)
        spss_form.addRow("SPSS 主程序 (.exe):", spss_row)

        proc_row = QHBoxLayout()
        self.process_edit = QLineEdit(str(config.process_macro_path or ""))
        self.process_edit.setPlaceholderText(r"可选，例如：C:\SPSS\PROCESS\process.sps")
        btn_browse_proc = QPushButton("浏览…")
        btn_browse_proc.clicked.connect(self._on_browse_process)
        proc_row.addWidget(self.process_edit, 1)
        proc_row.addWidget(btn_browse_proc)
        spss_form.addRow("PROCESS 宏文件:", proc_row)

        proc_tip = QLabel(
            "提示：若本机未配置 SPSS 或暂未安装 PROCESS 宏，仍可使用【半自动运行包】或离线体验样例。"
        )
        proc_tip.setWordWrap(True)
        proc_tip.setStyleSheet("color: #64748B; font-size: 11px;")
        spss_form.addRow("", proc_tip)
        layout.addWidget(spss_group)

        # 2. AI 助手设置
        llm_group = QGroupBox("AI 智能助手接口（可选，用于自动分组与论文解读）")
        llm_form = QFormLayout(llm_group)
        llm_form.setSpacing(10)

        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit(config.llm_api_key or "")
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("sk-...")
        self.btn_toggle_key = QPushButton("显示")
        self.btn_toggle_key.setCheckable(True)
        self.btn_toggle_key.toggled.connect(self._on_toggle_key)
        key_row.addWidget(self.api_key_edit, 1)
        key_row.addWidget(self.btn_toggle_key)
        llm_form.addRow("API Key:", key_row)

        self.base_url_edit = QLineEdit(config.llm_base_url)
        llm_form.addRow("接口地址 (Base URL):", self.base_url_edit)

        self.model_edit = QLineEdit(config.llm_model)
        llm_form.addRow("模型名称 (Model):", self.model_edit)
        layout.addWidget(llm_group)

        # 底部按钮
        btn_bar = QHBoxLayout()
        btn_bar.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("保存设置到本机 (.env)")
        btn_save.setObjectName("PrimaryBtn")
        btn_save.clicked.connect(self._on_save)
        btn_bar.addWidget(btn_cancel)
        btn_bar.addWidget(btn_save)
        layout.addLayout(btn_bar)

    def _on_toggle_key(self, checked: bool) -> None:
        self.api_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self.btn_toggle_key.setText("隐藏" if checked else "显示")

    def _on_scan_spss(self) -> None:
        found = discover_spss_executables()
        if found:
            self.spss_edit.setText(str(found[0]))
            QMessageBox.information(
                self,
                "扫描成功",
                f"已检测到本机 IBM SPSS Statistics：\n{found[0]}",
            )
        else:
            QMessageBox.warning(
                self,
                "未自动检测到 SPSS",
                "未在默认安装目录找到 stats.exe 或 spssb.exe，请点击【浏览…】手动选择。",
            )

    def _on_browse_spss(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 IBM SPSS Statistics 可执行文件",
            "",
            "可执行文件 (*.exe);;所有文件 (*.*)",
        )
        if path:
            self.spss_edit.setText(path)

    def _on_browse_process(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 Hayes PROCESS 宏文件 (.sps)",
            "",
            "SPSS 语法文件 (*.sps);;所有文件 (*.*)",
        )
        if path:
            self.process_edit.setText(path)

    def _on_save(self) -> None:
        spss_raw = self.spss_edit.text().strip()
        proc_raw = self.process_edit.text().strip()
        self._config = self._config.model_copy(
            update={
                "spss_executable_path": Path(spss_raw) if spss_raw else None,
                "process_macro_path": Path(proc_raw) if proc_raw else None,
                "llm_api_key": self.api_key_edit.text().strip() or None,
                "llm_base_url": self.base_url_edit.text().strip() or "https://api.openai.com/v1",
                "llm_model": self.model_edit.text().strip() or "gpt-4o-mini",
            }
        )
        save_env_config(self._config, self._env_path)
        self.accept()

    def updated_config(self) -> AppConfig:
        return self._config
