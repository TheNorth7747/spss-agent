"""量表维度可视化配置弹窗（通过勾选中文题干设置维度题项与反向计分题）。"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from src.core.data_loader import is_valid_spss_var_name
from src.schemas.cleaning import ScaleDimensionConfig, VariableMapping


class DimensionEditorDialog(QDialog):
    """新建或编辑量表维度弹窗，无需记忆或手输 SPSS 变量名。"""

    def __init__(
        self,
        mappings: list[VariableMapping],
        existing: Optional[ScaleDimensionConfig] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("配置量表维度与反向计分题")
        self.resize(720, 520)
        self._mappings = mappings
        self._result: Optional[ScaleDimensionConfig] = None

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        form = QFormLayout()
        self.label_edit = QLineEdit(existing.label if existing and existing.label else "")
        self.label_edit.setPlaceholderText("例如：学习动机")
        form.addRow("维度中文名称:", self.label_edit)

        self.name_edit = QLineEdit(existing.name if existing else "")
        self.name_edit.setPlaceholderText("合法英文名，例如：Motivation（字母开头，仅含字母数字下划线）")
        form.addRow("维度变量名 (英文):", self.name_edit)

        scale_row = QHBoxLayout()
        self.scale_preset = QComboBox()
        self.scale_preset.addItems(["5 点李克特量表 (1-5)", "7 点李克特量表 (1-7)", "自定义分值范围"])
        self.min_spin = QDoubleSpinBox()
        self.min_spin.setRange(-100, 100)
        self.min_spin.setValue(existing.min_val if existing else 1.0)
        self.max_spin = QDoubleSpinBox()
        self.max_spin.setRange(-100, 100)
        self.max_spin.setValue(existing.max_val if existing else 5.0)
        self.agg_combo = QComboBox()
        self.agg_combo.addItem("维度均分 (推荐)", "mean")
        self.agg_combo.addItem("维度总分", "sum")
        if existing and existing.aggregation == "sum":
            self.agg_combo.setCurrentIndex(1)

        self.scale_preset.currentIndexChanged.connect(self._on_preset_changed)
        scale_row.addWidget(self.scale_preset)
        scale_row.addWidget(QLabel("最小值:"))
        scale_row.addWidget(self.min_spin)
        scale_row.addWidget(QLabel("最大值:"))
        scale_row.addWidget(self.max_spin)
        scale_row.addWidget(QLabel("合成:"))
        scale_row.addWidget(self.agg_combo)
        form.addRow("计分规则:", scale_row)
        layout.addLayout(form)

        # 双栏勾选列表：左侧选题项，右侧选反向题
        lists_row = QHBoxLayout()

        left_box = QVBoxLayout()
        left_box.addWidget(QLabel("① 勾选属于该维度的题项："))
        self.items_list = QListWidget()
        left_box.addWidget(self.items_list, 1)

        right_box = QVBoxLayout()
        right_box.addWidget(QLabel("② 勾选其中需要【反向计分】的题项："))
        self.rev_list = QListWidget()
        right_box.addWidget(self.rev_list, 1)

        lists_row.addLayout(left_box, 1)
        lists_row.addLayout(right_box, 1)
        layout.addLayout(lists_row, 1)

        existing_items = set(existing.items) if existing else set()
        existing_rev = set(existing.reverse_items) if existing else set()

        for vm in mappings:
            text = f"{vm.spss_name} | {vm.original_name}"
            it = QListWidgetItem(text)
            it.setData(Qt.ItemDataRole.UserRole, vm.spss_name)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(
                Qt.CheckState.Checked if vm.spss_name in existing_items else Qt.CheckState.Unchecked
            )
            self.items_list.addItem(it)

            rit = QListWidgetItem(text)
            rit.setData(Qt.ItemDataRole.UserRole, vm.spss_name)
            rit.setFlags(rit.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            rit.setCheckState(
                Qt.CheckState.Checked if vm.spss_name in existing_rev else Qt.CheckState.Unchecked
            )
            self.rev_list.addItem(rit)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("确认保存维度")
        btn_ok.setObjectName("PrimaryBtn")
        btn_ok.clicked.connect(self._on_accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)

    def _on_preset_changed(self, idx: int) -> None:
        if idx == 0:
            self.min_spin.setValue(1.0)
            self.max_spin.setValue(5.0)
        elif idx == 1:
            self.min_spin.setValue(1.0)
            self.max_spin.setValue(7.0)

    def _on_accept(self) -> None:
        var_name = self.name_edit.text().strip()
        if not is_valid_spss_var_name(var_name):
            QMessageBox.warning(
                self,
                "变量名不合法",
                "维度英文变量名必须以英文字母开头，仅含字母/数字/下划线，且不能是 SPSS 保留字（如 ALL/AND/WITH）。",
            )
            return

        selected_items: list[str] = []
        for i in range(self.items_list.count()):
            it = self.items_list.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                selected_items.append(it.data(Qt.ItemDataRole.UserRole))

        selected_rev: list[str] = []
        for i in range(self.rev_list.count()):
            it = self.rev_list.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                code = it.data(Qt.ItemDataRole.UserRole)
                if code in selected_items:
                    selected_rev.append(code)

        if not selected_items:
            QMessageBox.warning(self, "未选择题项", "请至少勾选 1 道属于该维度的题项。")
            return

        try:
            self._result = ScaleDimensionConfig(
                name=var_name,
                label=self.label_edit.text().strip() or var_name,
                items=selected_items,
                reverse_items=selected_rev,
                min_val=float(self.min_spin.value()),
                max_val=float(self.max_spin.value()),
                aggregation=self.agg_combo.currentData(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "配置错误", str(exc))
            return

        self.accept()

    def dimension_config(self) -> Optional[ScaleDimensionConfig]:
        return self._result
