"""spss-agent 主窗口：左侧 5 步导航栏 + 右侧向导工作区 + 设置入口。"""

from __future__ import annotations

import ctypes
import sys
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src.desktop.dialogs.settings_dialog import SettingsDialog
from src.desktop.pages.step1_import import Step1ImportPage
from src.desktop.pages.step2_clean_diag import Step2CleanDiagPage
from src.desktop.pages.step3_analysis import Step3AnalysisPage
from src.desktop.pages.step4_execute import Step4ExecutePage
from src.desktop.pages.step5_export import Step5ExportPage
from src.desktop.state import AppSessionState
from src.desktop.theme import APP_STYLESHEET

STEP_META = [
    ("1. 导入问卷与量表", "上传 Excel / CSV / SPSS 数据，自动识别中文题干与李克特选项，配置量表维度"),
    ("2. 废卷筛查与体检", "一键剔除作答过短、直线作答、测谎题错误废卷，秒级检验信度 α 与效度 KMO"),
    ("3. 选择统计分析", "勾选需要做的描述、差异、相关、回归或中介效应分析，支持 AI 大白话辅助配置"),
    ("4. 运行本地 SPSS", "自动调用本机 SPSS 跑出原版结果（或导出半自动任务包 / 直接加载样例）"),
    ("5. 导出三线表与图", "生成期刊标准 Word 三线表、300 DPI 高清中介路径图与 AI 论文第四章解读"),
]


class MainWindow(QMainWindow):
    """教育心理学 SPSS 智能分析桌面端主窗口。"""

    def __init__(self, state: Optional[AppSessionState] = None) -> None:
        super().__init__()
        self.state = state or AppSessionState()
        self.setWindowTitle("spss-agent | 教育心理学问卷实证分析桌面工作台")
        self.resize(1220, 780)
        self.setMinimumSize(1020, 680)

        central = QWidget()
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 左侧导航栏
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(230)
        side_lay = QVBoxLayout(sidebar)
        side_lay.setContentsMargins(16, 20, 16, 18)
        side_lay.setSpacing(8)

        lbl_brand = QLabel("📊 spss-agent")
        lbl_brand.setObjectName("BrandTitle")
        lbl_sub = QLabel("计算确定性 · 语义智能化")
        lbl_sub.setObjectName("BrandSubtitle")
        side_lay.addWidget(lbl_brand)
        side_lay.addWidget(lbl_sub)
        side_lay.addSpacing(14)

        self.nav_buttons: list[QPushButton] = []
        for idx, (title, _) in enumerate(STEP_META):
            btn = QPushButton(title)
            btn.setObjectName("NavStepBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, i=idx: self.go_to_step(i))
            side_lay.addWidget(btn)
            self.nav_buttons.append(btn)

        side_lay.addStretch()

        self.btn_settings = QPushButton("⚙️ 环境与 AI 设置")
        self.btn_settings.setObjectName("SidebarActionBtn")
        self.btn_settings.clicked.connect(self.open_settings_dialog)
        side_lay.addWidget(self.btn_settings)

        outer.addWidget(sidebar)

        # 右侧主内容区
        right_panel = QWidget()
        right_lay = QVBoxLayout(right_panel)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)

        # 顶部步骤说明栏
        header = QFrame()
        header.setObjectName("HeaderBar")
        h_lay = QVBoxLayout(header)
        h_lay.setContentsMargins(22, 14, 22, 12)
        self.lbl_step_title = QLabel()
        self.lbl_step_title.setObjectName("HeaderTitle")
        self.lbl_step_desc = QLabel()
        self.lbl_step_desc.setObjectName("HeaderDesc")
        h_lay.addWidget(self.lbl_step_title)
        h_lay.addWidget(self.lbl_step_desc)
        right_lay.addWidget(header)

        # 中央页面堆栈
        self.stack = QStackedWidget()
        self.step1_page = Step1ImportPage(self.state)
        self.step2_page = Step2CleanDiagPage(self.state)
        self.step3_page = Step3AnalysisPage(self.state)
        self.step4_page = Step4ExecutePage(self.state)
        self.step5_page = Step5ExportPage(self.state)
        self.step4_page.open_settings_requested.connect(self.open_settings_dialog)

        for page in (
            self.step1_page,
            self.step2_page,
            self.step3_page,
            self.step4_page,
            self.step5_page,
        ):
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(20, 16, 20, 12)
            wl.addWidget(page)
            self.stack.addWidget(wrap)

        right_lay.addWidget(self.stack, 1)

        # 底部翻页导航栏
        footer = QFrame()
        footer.setObjectName("HeaderBar")
        f_lay = QHBoxLayout(footer)
        f_lay.setContentsMargins(20, 10, 20, 10)
        self.btn_prev = QPushButton("← 上一步")
        self.btn_prev.clicked.connect(lambda: self.go_to_step(self.stack.currentIndex() - 1))
        self.btn_next = QPushButton("下一步 →")
        self.btn_next.setObjectName("PrimaryBtn")
        self.btn_next.clicked.connect(lambda: self.go_to_step(self.stack.currentIndex() + 1))
        f_lay.addWidget(self.btn_prev)
        f_lay.addStretch()
        f_lay.addWidget(self.btn_next)
        right_lay.addWidget(footer)

        outer.addWidget(right_panel, 1)
        self.go_to_step(0)

    def go_to_step(self, index: int) -> None:
        if index < 0 or index >= len(STEP_META):
            return
        self.stack.setCurrentIndex(index)
        title, desc = STEP_META[index]
        self.lbl_step_title.setText(title)
        self.lbl_step_desc.setText(desc)

        for idx, btn in enumerate(self.nav_buttons):
            btn.setProperty("active", idx == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self.btn_prev.setEnabled(index > 0)
        self.btn_next.setEnabled(index < len(STEP_META) - 1)

    def open_settings_dialog(self) -> None:
        dlg = SettingsDialog(self.state.config, parent=self)
        if dlg.exec():
            self.state.config = dlg.updated_config()
            self.state.notify("config_updated")


def launch_desktop_app(argv: Optional[list[str]] = None) -> int:
    """启动 Windows 桌面端 GUI 应用。"""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("spss.agent.desktop.1.0")
        except Exception:
            pass

    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLESHEET)

    win = MainWindow()
    win.show()
    win.raise_()
    win.activateWindow()
    return app.exec()
