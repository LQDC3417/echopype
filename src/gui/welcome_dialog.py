"""应用启动欢迎页。"""

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
)

from src.gui.i18n import T


class WelcomeDialog(QDialog):
    """提供新建、打开和最近项目入口；关闭后主窗口保持空白。"""

    new_project_requested = Signal()
    open_project_requested = Signal()
    recent_project_requested = Signal(str)

    def __init__(self, recent_projects: list[str], parent=None):
        super().__init__(parent)
        self.setObjectName("welcomeDialog")
        self.setWindowTitle(T("welcome_title"))
        self.setModal(False)
        self.resize(440, 330 if recent_projects else 230)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        card = QFrame()
        card.setObjectName("welcomeCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(22, 20, 22, 18)
        card_layout.setSpacing(10)

        title = QLabel(T("welcome_title"))
        title.setObjectName("welcomeTitle")
        card_layout.addWidget(title)
        subtitle = QLabel(T("welcome_subtitle"))
        subtitle.setObjectName("welcomeSubtitle")
        card_layout.addWidget(subtitle)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.new_button = QPushButton(T("toolbar_import"))
        self.new_button.setObjectName("importRawButton")
        self.new_button.setProperty("cssClass", "primary")
        self.open_button = QPushButton(T("toolbar_open_project"))
        self.open_button.setObjectName("openProjectButton")
        buttons.addWidget(self.new_button)
        buttons.addWidget(self.open_button)
        card_layout.addLayout(buttons)

        recent_title = QLabel(T("welcome_recent"))
        recent_title.setObjectName("recentProjectsTitle")
        self.recent_empty_hint = QLabel(T("welcome_recent_empty"))
        self.recent_empty_hint.setObjectName("welcomeRecentEmpty")
        card_layout.addWidget(recent_title)
        self.recent_list = QListWidget()
        self.recent_list.setObjectName("recentProjects")
        for project in recent_projects:
            self.recent_list.addItem(f"{Path(project).name} — {project}")
            self.recent_list.item(self.recent_list.count() - 1).setData(256, project)
        has_recent = bool(recent_projects)
        recent_title.setVisible(has_recent)
        self.recent_list.setVisible(has_recent)
        self.recent_empty_hint.setVisible(not has_recent)
        if has_recent:
            card_layout.addWidget(self.recent_list, 1)
        else:
            card_layout.addWidget(self.recent_empty_hint)
        layout.addWidget(card)
        self.new_button.clicked.connect(self.new_project_requested)
        self.open_button.clicked.connect(self.open_project_requested)
        self.recent_list.itemActivated.connect(lambda item: self.recent_project_requested.emit(item.data(256)))
