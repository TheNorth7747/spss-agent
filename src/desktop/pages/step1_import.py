"""第 1 步：导入问卷与设置量表（支持文件拖拽、中文李克特自动识别与维度管理）。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.config import PROJECT_ROOT
from src.core.data_loader import load_survey_data
from src.desktop.dialogs.dimension_dialog import DimensionEditorDialog
from src.desktop.state import AppSessionState
from src.desktop.workers import AsyncTaskWorker
from src.llm.client import LLMClient
from src.schemas.cleaning import ScaleDimensionConfig


class FileDropZone(QFrame):
    """支持将 .xlsx / .csv / .sav 问卷拖入窗口的引导卡片。"""

    file_dropped = Signal(str)
    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(96)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_main = QLabel("📂 将问卷文件（.xlsx / .csv / .sav）拖拽到此处，或点击浏览选择")
        lbl_main.setStyleSheet("font-size: 14px; font-weight: bold; color: #1E4E8C;")
        lbl_sub = QLabel("系统会自动把长中文题干转成标准变量名，并自动识别李克特 5 点/7 点中文选项")
        lbl_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        lay.addWidget(lbl_main, 0, Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lbl_sub, 0, Qt.AlignmentFlag.AlignCenter)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if Path(url.toLocalFile()).suffix.lower() in {".xlsx", ".xls", ".csv", ".sav"}:
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.suffix.lower() in {".xlsx", ".xls", ".csv", ".sav"}:
                self.file_dropped.emit(str(p))
                return

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class Step1ImportPage(QWidget):
    """第 1 步页面：问卷导入、变量映射预览与量表维度配置。"""

    def __init__(self, state: AppSessionState, parent=None) -> None:
        super().__init__(parent)
        self.state = state
        self._worker: Optional[AsyncTaskWorker] = None

        root = QVBoxLayout(self)
        root.setSpacing(12)

        # 顶部导入区
        top_row = QHBoxLayout()
        self.drop_zone = FileDropZone()
        self.drop_zone.file_dropped.connect(self.load_file)
        self.drop_zone.clicked.connect(self._browse_file)
        top_row.addWidget(self.drop_zone, 3)

        demo_box = QVBoxLayout()
        self.btn_load_demo = QPushButton("✨ 加载内置 200 份\n教育心理学示例问卷")
        self.btn_load_demo.setObjectName("PrimaryBtn")
        self.btn_load_demo.setMinimumHeight(96)
        self.btn_load_demo.clicked.connect(self.load_demo_survey)
        demo_box.addWidget(self.btn_load_demo)
        top_row.addLayout(demo_box, 1)
        root.addLayout(top_row)

        self.lbl_file_status = QLabel("尚未导入问卷数据")
        self.lbl_file_status.setStyleSheet("color: #64748B; font-weight: bold;")
        root.addWidget(self.lbl_file_status)

        # 中部：变量映射表 + 数据预览表
        splitter = QSplitter(Qt.Orientation.Vertical)

        preview_tabs_box = QGroupBox("问卷字段自动识别与数据预览")
        prev_lay = QHBoxLayout(preview_tabs_box)

        self.mapping_table = QTableWidget(0, 4)
        self.mapping_table.setHorizontalHeaderLabels(["SPSS 变量名", "原始题干/列名", "测量尺度", "自动值标签"])
        self.mapping_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.mapping_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self.data_table = QTableWidget(0, 0)
        self.data_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        prev_lay.addWidget(self.mapping_table, 1)
        prev_lay.addWidget(self.data_table, 1)
        splitter.addWidget(preview_tabs_box)

        # 底部：量表维度配置区
        dim_group = QGroupBox("量表维度与反向计分设置（决定信度、效度体检与维度合成）")
        dim_lay = QVBoxLayout(dim_group)

        dim_btn_row = QHBoxLayout()
        self.btn_add_dim = QPushButton("+ 新建维度")
        self.btn_add_dim.setObjectName("PrimaryBtn")
        self.btn_add_dim.clicked.connect(self._on_add_dimension)

        self.btn_edit_dim = QPushButton("编辑选中")
        self.btn_edit_dim.clicked.connect(self._on_edit_dimension)

        self.btn_del_dim = QPushButton("删除选中")
        self.btn_del_dim.clicked.connect(self._on_delete_dimension)

        self.btn_demo_dims = QPushButton("一键填入示例问卷维度")
        self.btn_demo_dims.clicked.connect(self.load_demo_dimensions)

        dim_btn_row.addWidget(self.btn_add_dim)
        dim_btn_row.addWidget(self.btn_edit_dim)
        dim_btn_row.addWidget(self.btn_del_dim)
        dim_btn_row.addStretch()
        dim_btn_row.addWidget(self.btn_demo_dims)
        dim_lay.addLayout(dim_btn_row)

        dim_split = QHBoxLayout()
        self.dim_table = QTableWidget(0, 5)
        self.dim_table.setHorizontalHeaderLabels(["中文名称", "变量名", "题项数", "反向题", "计分规则"])
        self.dim_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.dim_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.dim_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        dim_split.addWidget(self.dim_table, 3)

        ai_box = QVBoxLayout()
        ai_box.addWidget(QLabel("🤖 AI 识别量表结构（可选）：粘贴题项说明"))
        self.ai_scale_text = QTextEdit()
        self.ai_scale_text.setPlaceholderText(
            "例如：第1-4题为学习动机（第3题反向），第5-7题为自我效能感，第8-10题为心理健康（第9题反向）"
        )
        self.ai_scale_text.setMaximumHeight(90)
        self.btn_ai_parse = QPushButton("AI 一键分组与识别反向题")
        self.btn_ai_parse.clicked.connect(self._on_ai_parse_scale)
        ai_box.addWidget(self.ai_scale_text)
        ai_box.addWidget(self.btn_ai_parse)
        dim_split.addLayout(ai_box, 2)

        dim_lay.addLayout(dim_split)
        splitter.addWidget(dim_group)
        root.addWidget(splitter, 1)

    def _browse_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择问卷数据文件",
            "",
            "问卷文件 (*.xlsx *.xls *.csv *.sav);;所有文件 (*.*)",
        )
        if path:
            self.load_file(path)

    def load_file(self, file_path: str | Path) -> bool:
        """读取问卷文件并刷新预览。"""
        try:
            ds = load_survey_data(file_path)
        except Exception as exc:
            QMessageBox.critical(self, "读取失败", f"无法读取数据文件：\n{exc}")
            return False

        self.state.dataset = ds
        self.state.dimensions = []
        self.state.reset_downstream(from_step=1)
        self.lbl_file_status.setText(
            f"✅ 已导入：{Path(file_path).name}（共 {len(ds.df)} 份问卷，{len(ds.df.columns)} 个字段）"
        )
        self.lbl_file_status.setStyleSheet("color: #16A34A; font-weight: bold;")
        self._refresh_mapping_and_preview()
        self._refresh_dim_table()
        self.state.notify("dataset_loaded")
        return True

    def load_demo_survey(self) -> bool:
        sample = PROJECT_ROOT / "tests" / "fixtures" / "sample_edu_psych_survey.csv"
        if not sample.exists():
            QMessageBox.warning(self, "文件缺失", f"未找到示例问卷：{sample}")
            return False
        ok = self.load_file(sample)
        if ok:
            self.load_demo_dimensions()
        return ok

    def load_demo_dimensions(self) -> None:
        """为内置示例问卷一键填入 3 个标准维度与反向题。"""
        ds = self.state.dataset
        if ds is None:
            QMessageBox.information(self, "提示", "请先导入问卷数据。")
            return
        by_orig = {m.original_name: m.spss_name for m in ds.mappings}
        required = [
            "1.我对学习有浓厚兴趣",
            "2.我愿意主动完成学习任务",
            "3.我经常感到学习毫无意义(反向)",
            "4.遇到困难我也能坚持学习",
            "5.我相信自己能学好这门课",
            "6.我有能力解决学习难题",
            "7.我能有效管理学习情绪",
            "8.我感到心情愉悦且有活力",
            "9.我常常感到焦虑和压抑(反向)",
            "10.我能积极应对学业压力",
        ]
        if not all(k in by_orig for k in required):
            QMessageBox.information(self, "提示", "当前文件不是内置示例问卷，请点击【+ 新建维度】自行配置。")
            return

        self.state.dimensions = [
            ScaleDimensionConfig(
                name="Motivation",
                label="学习动机",
                items=[by_orig[k] for k in required[:4]],
                reverse_items=[by_orig[required[2]]],
                min_val=1.0,
                max_val=5.0,
                aggregation="mean",
            ),
            ScaleDimensionConfig(
                name="SelfEfficacy",
                label="自我效能感",
                items=[by_orig[k] for k in required[4:7]],
                reverse_items=[],
                min_val=1.0,
                max_val=5.0,
                aggregation="mean",
            ),
            ScaleDimensionConfig(
                name="MentalHealth",
                label="心理健康",
                items=[by_orig[k] for k in required[7:10]],
                reverse_items=[by_orig[required[8]]],
                min_val=1.0,
                max_val=5.0,
                aggregation="mean",
            ),
        ]
        self._refresh_dim_table()
        self.state.notify("dimensions_updated")

    def _refresh_mapping_and_preview(self) -> None:
        ds = self.state.dataset
        if ds is None:
            return
        self.mapping_table.setRowCount(len(ds.mappings))
        for r, vm in enumerate(ds.mappings):
            self.mapping_table.setItem(r, 0, QTableWidgetItem(vm.spss_name))
            self.mapping_table.setItem(r, 1, QTableWidgetItem(vm.original_name))
            self.mapping_table.setItem(r, 2, QTableWidgetItem(vm.measure))
            v_str = ", ".join(f"{k}={v}" for k, v in list(vm.value_labels.items())[:3])
            if len(vm.value_labels) > 3:
                v_str += " ..."
            self.mapping_table.setItem(r, 3, QTableWidgetItem(v_str or "-"))

        head_df = ds.df.head(10)
        self.data_table.setRowCount(len(head_df))
        self.data_table.setColumnCount(len(head_df.columns))
        self.data_table.setHorizontalHeaderLabels([str(c) for c in head_df.columns])
        for r in range(len(head_df)):
            for c in range(len(head_df.columns)):
                val = head_df.iloc[r, c]
                self.data_table.setItem(r, c, QTableWidgetItem("" if val is None else str(val)))

    def _refresh_dim_table(self) -> None:
        dims = self.state.dimensions
        self.dim_table.setRowCount(len(dims))
        for r, d in enumerate(dims):
            self.dim_table.setItem(r, 0, QTableWidgetItem(d.label or d.name))
            self.dim_table.setItem(r, 1, QTableWidgetItem(d.name))
            self.dim_table.setItem(r, 2, QTableWidgetItem(f"{len(d.items)} 题"))
            self.dim_table.setItem(r, 3, QTableWidgetItem(", ".join(d.reverse_items) or "无"))
            agg_zh = "均分" if d.aggregation == "mean" else "总分"
            self.dim_table.setItem(r, 4, QTableWidgetItem(f"{int(d.min_val)}-{int(d.max_val)} ({agg_zh})"))

    def _on_add_dimension(self) -> None:
        if self.state.dataset is None:
            QMessageBox.information(self, "提示", "请先导入问卷数据。")
            return
        dlg = DimensionEditorDialog(self.state.dataset.mappings, parent=self)
        if dlg.exec():
            cfg = dlg.dimension_config()
            if cfg is not None:
                self.state.dimensions.append(cfg)
                self._refresh_dim_table()
                self.state.notify("dimensions_updated")

    def _on_edit_dimension(self) -> None:
        row = self.dim_table.currentRow()
        if row < 0 or row >= len(self.state.dimensions) or self.state.dataset is None:
            return
        dlg = DimensionEditorDialog(
            self.state.dataset.mappings,
            existing=self.state.dimensions[row],
            parent=self,
        )
        if dlg.exec():
            cfg = dlg.dimension_config()
            if cfg is not None:
                self.state.dimensions[row] = cfg
                self._refresh_dim_table()
                self.state.notify("dimensions_updated")

    def _on_delete_dimension(self) -> None:
        row = self.dim_table.currentRow()
        if row < 0 or row >= len(self.state.dimensions):
            return
        self.state.dimensions.pop(row)
        self._refresh_dim_table()
        self.state.notify("dimensions_updated")

    def _on_ai_parse_scale(self) -> None:
        if self.state.dataset is None:
            QMessageBox.information(self, "提示", "请先导入问卷数据。")
            return
        desc = self.ai_scale_text.toPlainText().strip()
        if not desc:
            QMessageBox.information(self, "提示", "请先粘贴量表题项说明。")
            return
        self.btn_ai_parse.setEnabled(False)
        self.btn_ai_parse.setText("AI 识别中…")

        def _task():
            client = LLMClient.from_config(self.state.config)
            return client.parse_scale_structure(self.state.dataset.mappings, desc)

        self._worker = AsyncTaskWorker(_task)
        self._worker.finished_ok.connect(self._on_ai_done)
        self._worker.failed.connect(self._on_ai_fail)
        self._worker.start()

    def _on_ai_done(self, suggestion) -> None:
        self.btn_ai_parse.setEnabled(True)
        self.btn_ai_parse.setText("AI 一键分组与识别反向题")
        self.state.dimensions = list(suggestion.dimensions)
        self._refresh_dim_table()
        self.state.notify("dimensions_updated")
        QMessageBox.information(self, "识别完成", f"已自动识别 {len(suggestion.dimensions)} 个量表维度！")

    def _on_ai_fail(self, err: str) -> None:
        self.btn_ai_parse.setEnabled(True)
        self.btn_ai_parse.setText("AI 一键分组与识别反向题")
        QMessageBox.warning(self, "AI 识别失败", f"未能完成自动识别：\n{err}")
