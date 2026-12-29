"""调查文件摘要与 RAW 文件列表。"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGroupBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.gui.i18n import T


class LeftPanel(QWidget):
    """左侧调查文件导航。"""

    def __init__(self, parent=None):
        super().__init__(parent)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setSpacing(6)
        layout.setContentsMargins(6, 6, 6, 6)

        # ── 调查摘要 + 源文件 ──
        layer_group = QGroupBox(T("nav_files"))
        layer_layout = QVBoxLayout(layer_group)
        layer_layout.setContentsMargins(8, 12, 8, 8)
        layer_layout.setSpacing(4)

        self.project_summary = QLabel(T("nav_no_project"))
        self.project_summary.setObjectName("projectSummary")
        self.project_summary.setWordWrap(True)
        layer_layout.addWidget(self.project_summary)

        self.survey_status = QLabel(T("nav_empty_hint"))
        self.survey_status.setObjectName("surveyStatus")
        self.survey_status.setWordWrap(True)
        layer_layout.addWidget(self.survey_status)

        self.file_list = QListWidget()
        self.file_list.setObjectName("surveyFiles")
        self.file_list.setToolTip(T("nav_files_hint"))
        self.file_list.setTextElideMode(Qt.ElideMiddle)
        self.file_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layer_layout.addWidget(self.file_list)

        layout.addWidget(layer_group)

        scroll.setWidget(container)
        main_layout.addWidget(scroll)
        self.update_survey()

    def update_survey(
        self, raw_files=(), config=None, has_data=False, busy=False,
        project_path=None, has_results=False, stale_results=(), status_text="",
    ):
        """刷新调查摘要、源文件列表和分析状态。"""
        config = config or {}
        reservoir = config.get("reservoir") or {}
        name = reservoir.get("name") or T("nav_survey")
        self.project_summary.setText(name if has_data else T("nav_no_project"))
        self.project_summary.setToolTip(str(project_path or T("nav_unsaved")))
        self.file_list.clear()
        for index, raw_file in enumerate(raw_files or (), 1):
            path = str(raw_file)
            item = QListWidgetItem(f"{index:02d}  {Path(path).name}")
            item.setToolTip(path)
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.file_list.addItem(item)
        count = self.file_list.count()
        if busy:
            status = T("nav_busy")
        elif has_data:
            result_status = T("nav_results_ready") if has_results else T("nav_pending")
            if stale_results:
                result_status = T("nav_stale", items=T("list_separator").join(stale_results))
            status = T("nav_loaded", count=count, status=result_status)
        else:
            status = T("nav_empty_hint")
        self.survey_status.setText(f"{status}\n{status_text}" if status_text else status)
