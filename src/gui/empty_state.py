"""未加载数据时的中央入口。"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from src.gui.i18n import T


class _SonarMark(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(48, 48)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#0E7480"), 1.6))
        painter.drawEllipse(2, 2, 44, 44)
        painter.drawArc(10, 10, 28, 28, 205 * 16, 130 * 16)
        painter.drawArc(17, 17, 14, 14, 205 * 16, 130 * 16)
        painter.drawLine(24, 25, 8, 38)
        painter.drawEllipse(22, 23, 4, 4)
        painter.end()


class EmptyStateWidget(QWidget):
    import_clicked = Signal()
    open_project_clicked = Signal()
    recent_project_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("emptyStateWidget")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)
        content = QWidget(self)
        content.setMaximumWidth(460)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        mark = _SonarMark(content)
        layout.addWidget(mark, alignment=Qt.AlignHCenter)
        title = QLabel(T("empty_title"), content)
        title.setObjectName("emptyTitle")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        subtitle = QLabel(T("empty_subtitle"), content)
        subtitle.setObjectName("emptySubtitle")
        subtitle.setAlignment(Qt.AlignCenter)
        layout.addWidget(subtitle)

        buttons = QHBoxLayout()
        buttons.addStretch()
        btn_import = QPushButton(T("empty_btn_import"), content)
        btn_import.setProperty("cssClass", "primary")
        btn_import.clicked.connect(self.import_clicked)
        buttons.addWidget(btn_import)
        btn_open = QPushButton(T("empty_btn_open"), content)
        btn_open.clicked.connect(self.open_project_clicked)
        buttons.addWidget(btn_open)
        buttons.addStretch()
        layout.addLayout(buttons)

        self._recent = QWidget(content)
        recent_layout = QVBoxLayout(self._recent)
        recent_layout.setContentsMargins(0, 10, 0, 0)
        recent_layout.setSpacing(3)
        caption = QLabel(T("empty_recent_title"), self._recent)
        caption.setObjectName("emptyRecentTitle")
        recent_layout.addWidget(caption)
        self._recent_rows = QVBoxLayout()
        self._recent_rows.setSpacing(2)
        recent_layout.addLayout(self._recent_rows)
        layout.addWidget(self._recent)

        hint = QLabel(T("empty_hint"), content)
        hint.setObjectName("emptyHint")
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        outer.addWidget(content, alignment=Qt.AlignHCenter)
        outer.addStretch(1)
        self.refresh_recent([])

    def refresh_recent(self, paths: list[str]):
        while self._recent_rows.count():
            item = self._recent_rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        shown = set()
        for path in paths:
            project = Path(path)
            if not project.is_file() or project in shown:
                continue
            shown.add(project)
            row = QPushButton(self._recent)
            row.setProperty("cssClass", "ghost")
            row.setAccessibleName(project.name)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(8, 2, 8, 2)
            name = QLabel(project.name, row)
            parent = QLabel(project.parent.name, row)
            parent.setProperty("muted", "true")
            name.setAttribute(Qt.WA_TransparentForMouseEvents)
            parent.setAttribute(Qt.WA_TransparentForMouseEvents)
            row_layout.addWidget(name)
            row_layout.addStretch()
            row_layout.addWidget(parent)
            row.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            row.clicked.connect(lambda checked=False, p=str(project): self.recent_project_clicked.emit(p))
            self._recent_rows.addWidget(row)
            if len(shown) == 3:
                break
        self._recent.setVisible(bool(shown))
