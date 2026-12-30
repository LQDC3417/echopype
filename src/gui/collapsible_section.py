"""可折叠参数区。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from src.gui.icons import make_icon


class CollapsibleSection(QWidget):
    def __init__(self, title: str, expanded: bool = True, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(4)
        self.header = QToolButton(header)
        self.header.setObjectName("collapsibleHeader")
        self.header.setText(title)
        self.header.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        header_layout.addWidget(self.header)
        self.summary = QLabel(header)
        self.summary.setObjectName("collapsibleSummary")
        self.summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header_layout.addWidget(self.summary, 1)
        layout.addWidget(header)

        self._body = QWidget(self)
        self.body_layout = QVBoxLayout(self._body)
        self.body_layout.setContentsMargins(8, 4, 8, 8)
        self.body_layout.setSpacing(6)
        layout.addWidget(self._body)
        rule = QFrame(self)
        rule.setObjectName("statusRule")
        rule.setFrameShape(QFrame.HLine)
        rule.setFixedHeight(1)
        layout.addWidget(rule)
        self.header.toggled.connect(self.set_expanded)
        self.set_expanded(expanded)

    def set_expanded(self, expanded: bool):
        self.header.setChecked(expanded)
        self.header.setIcon(make_icon("chevron_down" if expanded else "chevron_right"))
        self._body.setVisible(expanded)

    def is_expanded(self) -> bool:
        return self.header.isChecked()

    def set_summary(self, text: str):
        self.summary.setText(text)
