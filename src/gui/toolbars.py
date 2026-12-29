"""单行工作台工具栏（昼光实验室版）。"""

from enum import Enum

from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton,
    QSizePolicy, QSlider, QToolBar, QToolButton, QVBoxLayout, QWidget,
    QWidgetAction,
)

from src.gui.i18n import T
from src.gui.icons import icon, make_icon


class MouseMode(Enum):
    NAVIGATE = 0
    SELECT_NOISE = 1
    DRAW_BOTTOM = 2
    DRAW_LINE = 2
    INSPECT = 3
    PAN = 4


class DisplayPopover(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("displayPopover")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        layout.addWidget(QLabel(T("toolbar_color")))
        self.cmap_combo = QComboBox(self)
        # 昼光版默认色标为 viridis，jet 保留在列表中
        self.cmap_combo.addItems(["viridis", "jet", "inferno", "gray"])
        layout.addWidget(self.cmap_combo)
        self.slider_vmin, self.lbl_vmin = self._range_row(layout, "toolbar_sv_min", -70)
        self.slider_vmax, self.lbl_vmax = self._range_row(layout, "toolbar_sv_max", -20)
        reset = QPushButton(T("toolbar_reset_range"), self)
        reset.clicked.connect(self.reset_range)
        layout.addWidget(reset)

    def _range_row(self, layout, key, value):
        row = QHBoxLayout()
        row.addWidget(QLabel(T(key), self))
        slider = QSlider(Qt.Horizontal, self)
        slider.setRange(-100, 0)
        slider.setValue(value)
        row.addWidget(slider, 1)
        label = QLabel(str(value), self)
        label.setProperty("mono", "true")
        label.setMinimumWidth(32)
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(label)
        layout.addLayout(row)
        return slider, label

    def reset_range(self):
        self.slider_vmin.setValue(-70)
        self.slider_vmax.setValue(-20)


class ModeSegmentedWidget(QFrame):
    """五段式模式选择器：浅灰凹槽内的互斥按钮组。

    `mode_combo` 保留为隐藏子控件，仅作为索引与信号的兼容载体。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("modeSegmented")
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(1)

        self.mode_combo = QComboBox(self)
        self.mode_combo.setVisible(False)
        self.mode_combo.addItems(self._labels())

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self._buttons = []
        for index in range(len(MouseMode)):
            button = QToolButton(self)
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setCursor(Qt.PointingHandCursor)
            label = self._labels()[index]
            button.setToolTip(label)
            button.setAccessibleName(label)
            if index == MouseMode.PAN.value:
                button.setIcon(icon("pan_open"))
            else:
                button.setText(label)
            button.clicked.connect(lambda checked=False, i=index: self.mode_combo.setCurrentIndex(i))
            self.group.addButton(button, index)
            row.addWidget(button)
            self._buttons.append(button)
        self._buttons[0].setChecked(True)

        self.mode_combo.currentIndexChanged.connect(self._sync_buttons)

    @staticmethod
    def _labels():
        return [T("mode_navigate"), T("mode_select_noise"),
                T("mode_draw_bottom"), T("mode_inspect"), T("mode_pan")]

    def _sync_buttons(self, index):
        if 0 <= index < len(self._buttons):
            self._buttons[index].setChecked(True)

    def retranslate(self):
        labels = self._labels()
        for button, label in zip(self._buttons, labels):
            if button.icon().isNull():
                button.setText(label)
            button.setToolTip(label)


class MainToolBar(QToolBar):
    open_clicked = Signal()
    open_project_clicked = Signal()
    open_config_clicked = Signal()
    save_config_clicked = Signal()
    run_clicked = Signal()
    undo_clicked = Signal()
    redo_clicked = Signal()
    export_clicked = Signal()
    mode_changed = Signal(MouseMode)
    line_selected = Signal(str)
    draw_line_requested = Signal()
    colormap_changed = Signal(str, float, float)
    reset_view_clicked = Signal()
    fit_view_clicked = Signal()
    prev_file_clicked = Signal()
    next_file_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__("Main", parent)
        self.setObjectName("MainToolBar")
        self.setMovable(False)
        self.setIconSize(QSize(16, 16))
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setFixedHeight(40)
        self.setContentsMargins(0, 0, 0, 0)

        self.addAction(self._act("toolbar_import_raw", "import_raw", self.open_clicked, "Ctrl+I"))
        open_project = self._act(
            "toolbar_open_project", "open_project", self.open_project_clicked, "Ctrl+O"
        )
        # 工具栏用短标签给色标范围留出空间，提示保留完整操作名。
        open_project.setIconText(T("toolbar_open_short"))
        self.addAction(open_project)
        self.addSeparator()
        run = self._act("toolbar_run_all", "run_play", self.run_clicked, "F5",
                        icon_color="#FFFFFF")
        self._run_act = run
        self.addAction(run)
        self.widgetForAction(run).setObjectName("btnRunAll")
        self.addSeparator()
        for key, icon_name, signal, shortcut in (
            ("toolbar_undo", "undo", self.undo_clicked, "Ctrl+Z"),
            ("toolbar_redo", "redo", self.redo_clicked, "Ctrl+Y"),
        ):
            action = self._act(key, icon_name, signal, shortcut)
            self.addAction(action)
            self.widgetForAction(action).setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.addSeparator()

        # 模式分段选择器：隐藏的 mode_combo 与可见按钮组双向同步
        self._mode_segmented = ModeSegmentedWidget(self)
        self.mode_combo = self._mode_segmented.mode_combo
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.addWidget(self._mode_segmented)
        self.pan_button = self._mode_segmented._buttons[MouseMode.PAN.value]
        self.pan_button.setObjectName("panToolButton")
        self.line_combo = QComboBox(self)
        self.line_combo.setToolTip(T("edit_line"))
        self.line_combo.setFixedWidth(100)
        self.line_combo.currentIndexChanged.connect(
            lambda _: self.line_selected.emit(self.line_combo.currentData() or "")
        )
        self.addWidget(self.line_combo)
        self.draw_line_action = QAction(icon("ruler"), T("draw_line"), self)
        self.draw_line_action.triggered.connect(self.draw_line_requested)
        self.addAction(self.draw_line_action)
        self.widgetForAction(self.draw_line_action).setToolButtonStyle(Qt.ToolButtonIconOnly)
        reset = QAction(icon("reset"), T("toolbar_reset"), self)
        reset.triggered.connect(self.reset_view_clicked)
        self.addAction(reset)
        self.widgetForAction(reset).setToolButtonStyle(Qt.ToolButtonIconOnly)

        fit = self._act("toolbar_fit", "fit_view", self.fit_view_clicked)
        self.addAction(fit)
        self.widgetForAction(fit).setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.addSeparator()

        self.display_popover = DisplayPopover(self)
        self.cmap_combo = self.display_popover.cmap_combo
        self.slider_vmin = self.display_popover.slider_vmin
        self.slider_vmax = self.display_popover.slider_vmax
        self.lbl_vmin = self.display_popover.lbl_vmin
        self.lbl_vmax = self.display_popover.lbl_vmax
        self._display_button = QToolButton(self)
        self._display_button.setObjectName("btnDisplaySv")
        self._display_button.setMinimumWidth(128)
        self._display_button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._display_button.setIcon(make_icon("palette_sv"))
        self._display_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._display_button.setPopupMode(QToolButton.InstantPopup)
        self._display_menu = QMenu(self._display_button)
        display_action = QWidgetAction(self._display_menu)
        display_action.setDefaultWidget(self.display_popover)
        self._display_menu.addAction(display_action)
        self._display_button.setMenu(self._display_menu)
        self.addWidget(self._display_button)
        self.cmap_combo.currentTextChanged.connect(self._on_cmap_changed)
        self.slider_vmin.valueChanged.connect(self._on_sv_range_changed)
        self.slider_vmax.valueChanged.connect(self._on_sv_range_changed)
        self._range = (-70., -20.)
        self._update_display()

        spacer = QWidget(self)
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.addWidget(spacer)

        # 当前工程名：右对齐弱化文本，夹在两个按钮组之间
        self.lbl_project = QLabel("", self)
        self.lbl_project.setObjectName("toolbarProject")
        self.lbl_project.setProperty("muted", "true")
        self.lbl_project.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.addWidget(self.lbl_project)

        self._panels_button = QToolButton(self)
        self._panels_button.setObjectName("btnPanels")
        self._panels_button.setIcon(make_icon("panels"))
        self._panels_button.setText(T("toolbar_panels") + "  ▾")
        self._panels_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._panels_button.setPopupMode(QToolButton.InstantPopup)
        self._panels_menu = QMenu(self._panels_button)
        self._panels_button.setMenu(self._panels_menu)
        self.addWidget(self._panels_button)
        export = self._act("toolbar_export", "export", self.export_clicked, "Ctrl+E")
        self.addAction(export)

    def _act(self, key, icon, signal, shortcut=None, icon_color=None):
        if icon_color:
            # 主按钮为实心强调色底，图标必须同色系反白
            action = QAction(make_icon(icon, color=icon_color,
                                       active_color=icon_color,
                                       disabled_color=icon_color), T(key), self)
        else:
            action = QAction(make_icon(icon), T(key), self)
        if shortcut:
            action.setToolTip(T("tooltip_shortcut_fmt", text=T(key), shortcut=shortcut))
        if shortcut in ("Ctrl+I", "F5"):
            action.setShortcut(shortcut)
        action.triggered.connect(signal.emit)
        return action

    def set_panel_actions(self, actions):
        self._panels_menu.clear()
        for action in actions:
            self._panels_menu.addAction(action)

    def set_project_name(self, name: str):
        """工具栏右侧显示当前工程名，空字符串即隐藏。"""
        self.lbl_project.setMaximumWidth(150)
        self.lbl_project.setMinimumWidth(0)
        self.lbl_project.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.lbl_project.setToolTip(name or "")
        self.lbl_project.setText(self.lbl_project.fontMetrics().elidedText(name or "", Qt.ElideMiddle, 145))
        self.lbl_project.setVisible(bool(name))

    def retranslate_ui(self):
        self._mode_segmented.retranslate()
        self._panels_button.setText(T("toolbar_panels") + "  ▾")
        self._update_display()

    def _on_mode_changed(self, index):
        if 0 <= index < len(MouseMode):
            self.mode_changed.emit(MouseMode(index))

    def _on_cmap_changed(self, _):
        self._update_display()

    def _on_sv_range_changed(self, _):
        low, high = self._range
        if self.sender() is self.slider_vmin:
            low = min(-1, self.slider_vmin.value())
            if low >= high:
                high = low + 1
        else:
            high = max(-99, self.slider_vmax.value())
            if low >= high:
                low = high - 1
        self.set_display_values(self.cmap_combo.currentText(), low, high)
        self.colormap_changed.emit(self.cmap_combo.currentText(), low, high)

    def set_display_values(self, cmap, vmin, vmax):
        # 滑块以整 dB 步进，保留属性页或项目中指定的小数精度。
        with QSignalBlocker(self.cmap_combo), QSignalBlocker(self.slider_vmin), QSignalBlocker(self.slider_vmax):
            self.cmap_combo.setCurrentText("gray" if cmap == "grayscale" else cmap)
            self.slider_vmin.setValue(round(vmin))
            self.slider_vmax.setValue(round(vmax))
        self._range = (vmin, vmax)
        self._update_display(emit=False)

    def _update_display(self, emit=True):
        vmin, vmax = self._range
        self.lbl_vmin.setText(f"{vmin:g}")
        self.lbl_vmax.setText(f"{vmax:g}")
        cmap = self.cmap_combo.currentText()
        summary = T("toolbar_display_summary_fmt", cmap=cmap, vmin=f"{vmin:g}", vmax=f"{vmax:g}")
        self._display_button.setText(summary + " ▾")
        self._display_button.setToolTip(T("toolbar_display_sv") + " · " + summary)
        if emit:
            self.colormap_changed.emit(cmap, float(vmin), float(vmax))

    def set_editable_lines(self, lines) -> None:
        """更新可绘制线段列表；选择本身不改变绘制模式。"""
        current = self.line_combo.currentData()
        self.line_combo.blockSignals(True)
        self.line_combo.clear()
        for line in lines:
            self.line_combo.addItem(line.name, line.id)
        index = self.line_combo.findData(current)
        self.line_combo.setCurrentIndex(max(index, 0))
        self.line_combo.blockSignals(False)


StandardToolBar = MainToolBar
EchogramToolBar = MainToolBar
