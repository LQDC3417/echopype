"""Echogram 昼光纸白实验室界面主题（瑞士科研仪器风格）。"""

from pathlib import Path
from string import Template


THEME_TOKENS: dict[str, str] = {
    # 画布与外壳：白纸为底，浅灰只用于分区
    "bg_canvas": "#FFFFFF",
    "bg_shell": "#FFFFFF",
    "bg_panel": "#FFFFFF",
    "bg_subtle": "#F6F8FA",
    "bg_recess": "#F1F5F9",
    "bg_control": "#FFFFFF",
    "bg_control_hover": "#F1F5F9",
    # 描边：细线是这套界面的骨架
    "border": "#E2E8F0",
    "border_strong": "#CBD5E1",
    "border_subtle": "#EEF2F6",
    # 文字
    "text_primary": "#0F172A",
    "text_secondary": "#475569",
    "text_muted": "#94A3B8",
    # 强调色：仪器青
    "accent": "#0E7480",
    "accent_fill": "#0E7480",
    "accent_hover": "#0B5C66",
    "accent_pressed": "#084A52",
    "accent_tint": "#ECFEFF",
    "accent_soft": "#F0FDFA",
    # 状态
    "ok_fg": "#047857",
    "ok_bg": "#ECFDF5",
    "ok_border": "#A7F3D0",
    "warn_fg": "#B45309",
    "warn_bg": "#FFFBEB",
    "warn_border": "#FDE68A",
    "err_fg": "#B91C1C",
    "err_bg": "#FEF2F2",
    "err_border": "#FECACA",
    "danger": "#DC2626",
    "danger_hover": "#B91C1C",
}


def get_daylight_theme() -> str:
    """构造含绝对路径图标的昼光样式表。"""
    icon_dir = Path(__file__).parent / "assets" / "icons"
    urls = {name: f'url("{(icon_dir / (name + ".svg")).resolve().as_posix()}")'
            for name in ("check", "chevron_down", "chevron_up", "chevron_right", "close")}
    return Template("""
QMainWindow, QDialog, QMessageBox {
    background-color: $bg_shell;
    color: $text_primary;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 12px;
}
QMenuBar, QStatusBar, QDockWidget::title, QScrollArea {
    background-color: $bg_shell;
    color: $text_primary;
}
QMenuBar { border-bottom: 1px solid $border; padding: 2px; }
QMenuBar::item { padding: 4px 10px; border-radius: 3px; }
QMenuBar::item:selected, QMenuBar::item:pressed { background-color: $bg_control_hover; }
QMenu {
    background-color: $bg_panel;
    color: $text_primary;
    border: 1px solid $border_strong;
    border-radius: 4px;
    padding: 4px;
}
QMenu::item { padding: 5px 24px 5px 12px; }
QMenu::item:selected { background-color: $accent_tint; color: $accent; }
QMenu::item:disabled { color: $text_muted; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
QMenu::indicator:checked { image: $check; }

QToolBar {
    background-color: $bg_shell;
    color: $text_primary;
    border: none;
    border-bottom: 1px solid $border;
    padding: 2px 5px;
    spacing: 1px;
}
QToolBar QToolButton, QToolButton#collapsibleHeader {
    background-color: transparent;
    color: $text_primary;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 3px 6px;
}
QToolBar QToolButton { font-size: 12px; padding: 3px 3px; }
QToolBar QToolButton:hover, QToolButton#collapsibleHeader:hover {
    background-color: $bg_control_hover;
}
QToolBar QToolButton:checked { background-color: $accent_tint; color: $accent; }
QToolBar QToolButton:disabled { color: $text_muted; }
QToolBar::separator { width: 1px; background-color: $border; margin: 6px 3px; }
QToolBar QToolButton#btnRunAll, QToolButton#btnRunAll {
    background-color: $accent_fill;
    color: #FFFFFF;
    font-weight: 600;
    border: 1px solid $accent_fill;
    border-radius: 3px;
    padding: 4px 9px;
}
QToolButton#btnRunAll:hover { background-color: $accent_hover; border-color: $accent_hover; }
QToolButton#btnRunAll:pressed { background-color: $accent_pressed; border-color: $accent_pressed; }
QToolButton#collapsibleHeader { text-align: left; font-weight: 600; color: $text_primary; }
/* 显示/Sv 与面板按钮：收紧下拉小三角与文字的间距 */
/* 下拉箭头画在按钮文本内，指示器归零，避免 QSS 宽度不参与 sizeHint 导致右侧空白 */
QToolButton#btnDisplaySv, QToolButton#btnPanels { padding: 3px 8px; border: 1px solid $border; background-color: $bg_shell; }
QToolButton#btnDisplaySv:hover, QToolButton#btnPanels:hover { background-color: $bg_control_hover; border-color: $border_strong; }
QToolButton#btnDisplaySv::menu-indicator, QToolButton#btnPanels::menu-indicator {
    image: none;
    width: 0;
    height: 0;
}

/* 顶部工具栏内的模式分段选择器：浅灰凹槽 + 白色选中块 */
#modeSegmented {
    background-color: #EEF1F4;
    border: 1px solid #CFD7E0;
    border-radius: 2px;
}
#modeSegmented QToolButton {
    background-color: transparent;
    color: $text_secondary;
    border: 1px solid transparent;
    border-radius: 1px;
    padding: 3px 5px;
    font-size: 11px;
}
#modeSegmented QToolButton:hover { color: $text_primary; }
#modeSegmented QToolButton:checked {
    background-color: #FFFFFF;
    color: #0E7480;
    border: 1px solid #CFD7E0;
    font-weight: 600;
}

/* 流水线步骤条：浅灰底，节点为白底描边胶囊 */
QWidget#pipelineStrip { background-color: $bg_subtle; border-bottom: 1px solid $border; }
QLabel#stepNode {
    color: $text_secondary; font-size: 11px;
    background-color: #FFFFFF; border: 1px solid #D7DFE7;
    border-radius: 2px; padding: 2px 6px;
}
QLabel#stepNode[state="done"] { color: $accent; background-color: #FFFFFF; border: 1px solid #D7DFE7; }
QLabel#stepNode[state="active"] {
    color: #0E7480; background-color: #E6F4F6;
    border: 1px solid #0E7480; font-weight: 600;
}
QLabel#stepNode[state="idle"] { color: $text_muted; background-color: #FFFFFF; }
QLabel#stepArrow { color: $text_muted; font-size: 11px; }
QLabel#pipelineMeta { color: #0E7480; font-size: 11px; font-weight: 500; }

/* Sv 变量切换：凹槽内的分段按钮，弱化默认按钮观感 */
#varSegmented {
    background-color: #EEF1F4;
    border: 1px solid #CFD7E0;
    border-radius: 2px;
}
#varSegmented QToolButton {
    background-color: transparent;
    color: $text_secondary;
    border: 1px solid transparent;
    border-radius: 1px;
    padding: 1px 7px;
    font-size: 11px;
}
#varSegmented QToolButton:hover { color: $text_primary; }
#varSegmented QToolButton:checked {
    background-color: #FFFFFF;
    color: #0E7480;
    border: 1px solid #CFD7E0;
    font-weight: 600;
}

/* 绘图卡片与探针浮卡 */
QWidget#plotCard { background-color: $bg_canvas; border: 1px solid $border; }
QLabel#plotTitle { color: $text_primary; font-size: 13px; font-weight: 600; }
/* 声学图画布：与深度/航次标尺齐平的细轴框 */
QFrame#echogramFrame { background-color: $bg_canvas; border: none; }
QWidget#probeCard {
    background-color: rgba(255, 255, 255, 240);
    border: 1px solid #CFD7E0;
    border-left: 3px solid #0E7480;
    border-radius: 2px;
}
QLabel#probeLabel { color: $text_muted; font-size: 11px; }
QLabel#probeValue { color: $text_primary; font-size: 11px; }
QWidget#depthRuler, QWidget#pingRuler { background-color: $bg_canvas; }

QWidget#contextHeaderBar {
    background-color: $bg_shell;
    border-bottom: 1px solid $border;
}
QWidget#emptyStateWidget { background-color: $bg_canvas; }
QScrollArea > QWidget > QWidget, QWidget#scrollContainer { background-color: $bg_panel; }

QLabel, QCheckBox, QRadioButton { background-color: transparent; }
QLabel { color: $text_primary; }
QLabel[muted="true"] { color: $text_muted; }
QLabel#infoLabel { color: $text_secondary; }
QLabel#infoValue { color: $text_primary; }
QLabel[mono="true"], QStatusBar QLabel, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI", monospace;
}
QLabel#statusStep { color: $accent; background-color: $accent_tint; padding: 2px 6px; border-radius: 3px; }
QFrame#statusRule { color: $border; background-color: $border; }
QLabel#emptyTitle { font-size: 18px; font-weight: 600; color: $text_primary; }
QLabel#emptySubtitle { color: $text_secondary; }
QLabel#emptyHint { color: $text_muted; }
QLabel#emptyRecentTitle { color: $text_muted; font-size: 11px; font-weight: 600; }
QLabel#collapsibleSummary { color: $text_muted; font-size: 11px; }
QLabel#regionCount { color: $text_secondary; font-size: 11px; }

/* 双列参数矩阵：小字标签 + 凹槽输入框 */
QLabel[fieldLabel="true"] { color: #5B6876; font-size: 10px; letter-spacing: 0.2px; }
QComboBox[fieldBox="true"], QSpinBox[fieldBox="true"], QDoubleSpinBox[fieldBox="true"], QLineEdit[fieldBox="true"] {
    background-color: $bg_subtle; border: 1px solid $border; border-radius: 3px;
}
QComboBox[fieldBox="true"]:hover, QSpinBox[fieldBox="true"]:hover,
QDoubleSpinBox[fieldBox="true"]:hover, QLineEdit[fieldBox="true"]:hover { border-color: $border_strong; }
QComboBox[fieldBox="true"]:focus, QSpinBox[fieldBox="true"]:focus,
QDoubleSpinBox[fieldBox="true"]:focus, QLineEdit[fieldBox="true"]:focus {
    background-color: #FFFFFF; border-color: $accent;
}

/* 分区小标题 */
QLabel[sectionCaption="true"] { color: $text_secondary; font-size: 11px; font-weight: 600; }

/* 质检徽章 */
QLabel[qcBadge="true"] { font-size: 11px; padding: 1px 6px; border-radius: 3px; border: 1px solid $border; }
QLabel[qcBadge="true"][state="ok"] { color: $ok_fg; background-color: $ok_bg; border-color: $ok_border; }
QLabel[qcBadge="true"][state="warn"] { color: $warn_fg; background-color: $warn_bg; border-color: $warn_border; }
QLabel[qcBadge="true"][state="fail"] { color: $err_fg; background-color: $err_bg; border-color: $err_border; }
QLabel[qcBadge="true"][state="none"] { color: $text_muted; background-color: $bg_subtle; }

/* 底部常驻操作条 */
QWidget#stickyBar { background-color: $bg_shell; border-top: 1px solid $border; }

QPushButton {
    background-color: $bg_control;
    color: $text_primary;
    border: 1px solid $border_strong;
    border-radius: 3px;
    padding: 5px 10px;
}
QPushButton:hover { background-color: $bg_control_hover; border-color: $accent; }
QPushButton:pressed { background-color: $accent_tint; }
QPushButton:disabled { background-color: $bg_subtle; color: $text_muted; border-color: $border; }
QPushButton[cssClass="primary"] {
    background-color: $accent_fill; color: #FFFFFF; border-color: $accent_fill; font-weight: 600;
}
QPushButton[cssClass="primary"]:hover { background-color: $accent_hover; border-color: $accent_hover; }
QPushButton[cssClass="primary"]:pressed { background-color: $accent_pressed; border-color: $accent_pressed; }
QPushButton[cssClass="danger"] { background-color: $danger; color: #FFFFFF; border-color: $danger; }
QPushButton[cssClass="danger"]:hover { background-color: $danger_hover; border-color: $danger_hover; }
QPushButton[cssClass="ghost"] { background-color: transparent; border-color: transparent; color: $text_secondary; }
QPushButton[cssClass="ghost"]:hover { background-color: $bg_control_hover; color: $text_primary; }

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background-color: $bg_control;
    color: $text_primary;
    border: 1px solid $border_strong;
    border-radius: 3px;
    padding: 3px 6px;
    selection-background-color: $accent;
    selection-color: #FFFFFF;
}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover,
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {
    border-color: $accent;
}
QComboBox::drop-down { border: none; width: 18px; }
QComboBox::down-arrow { image: $chevron_down; width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    background-color: $bg_panel; color: $text_primary;
    border: 1px solid $border_strong;
    selection-background-color: $accent_tint; selection-color: $accent;
    outline: none;
}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    background-color: $bg_subtle; border: none; width: 16px;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: $chevron_up; width: 9px; height: 9px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: $chevron_down; width: 9px; height: 9px; }
QSlider::groove:horizontal { height: 3px; background-color: $border_strong; border-radius: 2px; }
QSlider::handle:horizontal {
    background-color: $accent; width: 12px; height: 12px;
    margin: -5px 0; border: 1px solid #FFFFFF; border-radius: 6px;
}
QSlider::handle:horizontal:hover { background-color: $accent_hover; }

QCheckBox, QRadioButton { color: $text_primary; spacing: 6px; }
QCheckBox::indicator {
    width: 15px; height: 15px; background-color: #FFFFFF;
    border: 1px solid $border_strong; border-radius: 3px;
}
QCheckBox::indicator:checked { background-color: $accent_fill; border-color: $accent; image: $check; }
QCheckBox::indicator:disabled { background-color: $bg_subtle; border-color: $border; }
QRadioButton::indicator {
    width: 15px; height: 15px; background-color: #FFFFFF;
    border: 1px solid $border_strong; border-radius: 8px;
}
QRadioButton::indicator:checked { background-color: $accent; border: 4px solid #FFFFFF; }

QTreeView, QListView, QListWidget, QTableWidget, QPlainTextEdit {
    background-color: $bg_panel; color: $text_primary;
    border: 1px solid $border; outline: none;
    alternate-background-color: $bg_subtle;
    selection-background-color: $accent_tint; selection-color: $accent;
}
QTreeView::item, QListWidget::item { padding: 4px 6px; }
QTreeView::branch:has-children:closed { image: $chevron_right; }
QTreeView::branch:has-children:open { image: $chevron_down; }
QTreeView::item:selected, QListWidget::item:selected,
QTableWidget::item:selected { background-color: $accent_tint; color: $accent; }
QTreeView::item:hover, QListWidget::item:hover { background-color: $bg_control_hover; }
QTableWidget { gridline-color: $border_subtle; }
QTableWidget::item { padding: 3px 6px; }
QHeaderView::section {
    background-color: $bg_subtle; color: $text_secondary;
    border: none; border-right: 1px solid $border;
    border-bottom: 1px solid $border; padding: 5px 8px; font-size: 11px; font-weight: 600;
}
/* 332px 检视栏内表格：压缩表头与单元格，杜绝横向滚动 */
QTableWidget#inspTable { font-size: 10px; }
QTableWidget#inspTable::item { padding: 2px 3px; }
QTableWidget#inspTable QHeaderView::section {
    padding: 3px 3px; font-size: 10px; font-weight: 600;
}
QGroupBox {
    background-color: $bg_panel; color: $text_secondary;
    border: 1px solid $border; border-radius: 3px;
    margin-top: 12px; padding-top: 12px; font-weight: 600; font-size: 11px;
}
QGroupBox[collapsible="true"] {
    margin: 0; padding: 0; border: none; font-weight: 400;
}
QTabWidget#propertyTaskTabs QTabBar::tab { padding: 6px 5px; }
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    background-color: $bg_shell;
    color: $text_secondary;
}
QTabWidget::pane { background-color: $bg_panel; border: 1px solid $border; top: -1px; }
QTabBar::tab {
    background-color: $bg_subtle; color: $text_secondary;
    border: 1px solid $border; border-bottom: none;
    padding: 6px 12px; margin-right: 2px; font-size: 11px;
}
QTabBar::tab:selected { background-color: $bg_panel; color: $accent; border-bottom: 2px solid $accent; font-weight: 600; }
QTabBar::tab:hover:!selected { background-color: $bg_control_hover; color: $text_primary; }
QSplitter::handle { background-color: $border; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
QSplitter::handle:hover { background-color: $accent; }

QDockWidget { color: $text_primary; font-size: 11px; font-weight: 600; }
QDockWidget::title { background-color: $bg_shell; border-bottom: 1px solid $border; padding: 5px 8px; text-align: left; }
QDockWidget::close-button, QDockWidget::float-button {
    background-color: transparent; border: none; padding: 2px;
}
QDockWidget::close-button { image: $close; }
QDockWidget::close-button:hover, QDockWidget::float-button:hover { background-color: $bg_control_hover; }
QScrollBar:vertical { background-color: $bg_subtle; width: 9px; margin: 0; }
QScrollBar:horizontal { background-color: $bg_subtle; height: 9px; margin: 0; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background-color: $border_strong; border-radius: 4px; }
QScrollBar::handle:vertical { min-height: 30px; }
QScrollBar::handle:horizontal { min-width: 30px; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background-color: $text_muted; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background-color: transparent; }
QStatusBar { background-color: $bg_shell; border-top: 1px solid $border; color: $text_secondary; font-size: 11px; }
QStatusBar QLabel { color: $text_secondary; padding: 0 2px; }
QStatusBar::item { border: none; }
QProgressBar {
    background-color: $bg_recess; color: $text_primary;
    border: 1px solid $border; border-radius: 3px; text-align: center;
}
QProgressBar::chunk { background-color: $accent; }
QToolTip {
    background-color: $text_primary; color: #FFFFFF;
    border: 1px solid $text_primary; border-radius: 3px; padding: 5px;
}
QDialog, QMessageBox { background-color: $bg_shell; }
QMessageBox QPushButton { min-width: 80px; }
""").substitute(THEME_TOKENS, **urls)


CHROME_COLORS = {
    "panel": THEME_TOKENS["bg_panel"],
    "border": THEME_TOKENS["border"],
    "text": THEME_TOKENS["text_primary"],
    "secondary": THEME_TOKENS["text_secondary"],
    "disabled": THEME_TOKENS["text_muted"],
    "accent": THEME_TOKENS["accent"],
}

LIGHT_THEME = get_daylight_theme()
DAYLIGHT_THEME = LIGHT_THEME
DARK_THEME = LIGHT_THEME
APP_STYLESHEET = LIGHT_THEME
