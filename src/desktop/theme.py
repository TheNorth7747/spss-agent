"""Windows 11 学术风 PySide6 QSS 样式表与高分屏排版常量。"""

from __future__ import annotations

APP_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #F4F6FA;
    color: #1E293B;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget {
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    color: #1E293B;
}

QFrame#Sidebar {
    background-color: #1E3A5F;
    border: none;
}

QLabel#BrandTitle {
    color: #FFFFFF;
    font-size: 18px;
    font-weight: bold;
}

QLabel#BrandSubtitle {
    color: #CBD5E1;
    font-size: 11px;
}

QPushButton#NavStepBtn {
    text-align: left;
    padding: 11px 14px;
    border-radius: 8px;
    border: none;
    color: #E2E8F0;
    background-color: transparent;
    font-size: 13px;
}

QPushButton#NavStepBtn:hover {
    background-color: rgba(255, 255, 255, 0.10);
}

QPushButton#NavStepBtn[active="true"] {
    background-color: #2563EB;
    color: #FFFFFF;
    font-weight: bold;
}

QPushButton#SidebarActionBtn {
    text-align: center;
    padding: 9px 12px;
    border-radius: 6px;
    border: 1px solid rgba(255, 255, 255, 0.28);
    color: #FFFFFF;
    background-color: rgba(255, 255, 255, 0.08);
    font-size: 12px;
}

QPushButton#SidebarActionBtn:hover {
    background-color: rgba(255, 255, 255, 0.18);
}

QFrame#HeaderBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
}

QLabel#HeaderTitle {
    font-size: 17px;
    font-weight: bold;
    color: #0F172A;
}

QLabel#HeaderDesc {
    font-size: 12px;
    color: #64748B;
}

QFrame#Card, QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}

QGroupBox {
    margin-top: 10px;
    padding-top: 14px;
    font-weight: bold;
    color: #1E4E8C;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    background-color: #FFFFFF;
}

QFrame#DropZone {
    background-color: #F8FAFC;
    border: 2px dashed #93C5FD;
    border-radius: 12px;
}

QFrame#DropZone:hover {
    background-color: #EFF6FF;
    border-color: #2563EB;
}

QFrame#KpiCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}

QLabel#KpiValue {
    font-size: 22px;
    font-weight: bold;
    color: #1E4E8C;
}

QLabel#KpiLabel {
    font-size: 12px;
    color: #64748B;
}

QPushButton {
    padding: 7px 14px;
    border-radius: 6px;
    border: 1px solid #CBD5E1;
    background-color: #FFFFFF;
    color: #1E293B;
}

QPushButton:hover {
    background-color: #F1F5F9;
    border-color: #94A3B8;
}

QPushButton:disabled {
    background-color: #E2E8F0;
    color: #94A3B8;
}

QPushButton#PrimaryBtn {
    background-color: #1E4E8C;
    border: 1px solid #1E4E8C;
    color: #FFFFFF;
    font-weight: bold;
    padding: 8px 18px;
}

QPushButton#PrimaryBtn:hover {
    background-color: #2563EB;
    border-color: #2563EB;
}

QPushButton#SuccessBtn {
    background-color: #16A34A;
    border: 1px solid #16A34A;
    color: #FFFFFF;
    font-weight: bold;
    padding: 8px 18px;
}

QPushButton#SuccessBtn:hover {
    background-color: #15803D;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 5px 8px;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #2563EB;
}

QTableWidget, QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    gridline-color: #F1F5F9;
    selection-background-color: #DBEAFE;
    selection-color: #1E3A5F;
}

QHeaderView::section {
    background-color: #F8FAFC;
    color: #334155;
    font-weight: bold;
    padding: 6px;
    border: none;
    border-bottom: 1px solid #E2E8F0;
}

QTabWidget::pane {
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    background-color: #FFFFFF;
    padding: 6px;
}

QTabBar::tab {
    background-color: #E2E8F0;
    color: #475569;
    padding: 8px 16px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 4px;
}

QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #1E4E8C;
    font-weight: bold;
}

QFrame#BannerSuccess {
    background-color: #DCFCE7;
    border: 1px solid #86EFAC;
    border-radius: 8px;
}

QFrame#BannerInfo {
    background-color: #DBEAFE;
    border: 1px solid #93C5FD;
    border-radius: 8px;
}

QFrame#BannerWarning {
    background-color: #FEF3C7;
    border: 1px solid #FCD34D;
    border-radius: 8px;
}

QFrame#BannerNeutral {
    background-color: #F1F5F9;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
}
"""
