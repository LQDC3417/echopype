"""昼光工作台主窗口，保留项目、通道、分析与停靠布局的状态管理。"""

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence
from PySide6.QtWidgets import (
    QColorDialog,
    QDockWidget,
    QApplication,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.gui.i18n import T, set_language
from src.gui.navigation_bar import EchogramNavBar
from src.gui.property_panel import OffsetLineDialog, PropertyPanel
from src.gui.region_panel import RegionBrowserWidget
from src.gui.stats_dialog import StatsDialog
from src.gui.status_bar import MainStatusBar
from src.gui.toolbars import MainToolBar, MouseMode
from src.gui.plot_card import EchogramPlotCard, SedEchogramPlotCard
from src.gui.empty_state import EmptyStateWidget
from src.gui.workers import MergeFilesWorker
from src.viz.opengl_renderer import EchogramRenderer
from src.viz.sed_echogram import SedEchogramRenderer
from src.core.lines import LineManager
from src.core.region import AnalysisRegion

from src.gui.handlers import (
    FileMixin,
    ProcessingMixin,
    AnalysisMixin,
    InteractionMixin,
)

logger = logging.getLogger(__name__)


class _LogBridge(QObject):
    """信号桥：后台线程 → 主线程日志面板"""
    log_record = Signal(str)


class _QtLogHandler(logging.Handler):
    """线程安全的 logging Handler：通过 Qt 信号将日志从任意线程桥接到主线程"""

    def __init__(self):
        super().__init__()
        self._bridge = _LogBridge()

    @property
    def log_record(self):
        return self._bridge.log_record

    def emit(self, record):
        try:
            msg = self.format(record)
            self._bridge.log_record.emit(msg)
        except Exception:
            self.handleError(record)


class MainWindow(QMainWindow, FileMixin, ProcessingMixin, AnalysisMixin, InteractionMixin):
    """Echoview 风格主窗口 — 鱼类声学资源评估系统"""

    # 流水线进度信号
    default_colormap = "viridis"
    pipeline_step = Signal(str)       # 步骤名称
    pipeline_done = Signal()          # 全部完成

    def __init__(self):
        super().__init__()
        self.setWindowTitle(T("app_title"))
        self._ui_settings = QSettings("Echopype", "FishAcoustics")
        self._ui_persistence_enabled = QApplication.applicationName() == "Echogram"
        self._focus_restore_state = None
        self._set_screen_aware_default_size()

        # ── 状态 ──
        self._config: dict | None = None
        self._echodata = None
        self._ds_Sv = None            # 完整 Sv（含水底数据）
        self._ds_Sv_all = None        # 全通道原始数据唯一所有者
        self._ds_Sv_analysis = None   # 分析区域裁剪后的 Sv（表线~底线）
        self._noise_mask_manual = None
        self._selected_ping_range = None
        self._bottom_line = None
        self._bottom_manually_edited = False  # 底线是否被手动编辑过
        self._surface_depth_m = 2.0  # 表线深度（米）
        self.line_manager = LineManager()
        self.analysis_region: AnalysisRegion | None = None
        self.display_settings = {"colormap": self.default_colormap, "vmin": -90.0, "vmax": -30.0}
        self._active_line_id = LineManager.SURFACE_ID
        self._analysis_region_enabled = False  # 分析区域限定（仅控制 UI 渲染，不影响分析裁剪）
        self._schools_mask = None
        self._schools_df = None
        self._integration_df = None
        self._real_sed_df = None
        self._real_sed_grid_df = None
        self._noise_applied = False
        self._current_worker = None
        self._close_pending = False
        self._closing = False
        self._project_dirty = False
        self._current_channel = ""
        self._channel_states: dict[str, dict] = {}
        self._channel_corrected: dict[str, object] = {}
        self._project_channel_config: dict = {}
        self._undo_stack = []
        self._redo_stack = []
        self._current_mode = MouseMode.NAVIGATE
        self._run_all_chain = False
        self._continue_integration_after_noise = False
        self._stale_results: set[str] = set()
        self._input_incomplete = False
        self._incomplete_results: set[str] = set()
        self._parameter_timers: dict[str, QTimer] = {}
        self._parameter_callbacks = {}
        self._processing_dialogs = {}
        self._file_cache: dict[str, dict] = {}  # {path_str: {"sv": array, "ds": Dataset, "bottom": array}}

        # 变量缓存
        self._variable_cache = {}
        self._display_to_key = {}  # 显示名 → 缓存 key 的反向映射

        # 防抖
        self._noise_timer = QTimer(self)
        self._noise_timer.setSingleShot(True)
        self._noise_timer.setInterval(400)
        self._noise_timer.timeout.connect(self._apply_noise_params)

        self._setup_menubar()
        self._setup_ui()
        self._register_dock_view_actions()
        self._restore_ui_state()
        self._connect_signals()
        self._apply_default_config()
        self._refresh_workbench()

        # 流水线信号
        self.pipeline_step.connect(self.statusbar.set_step)
        self.pipeline_step.connect(self._message_text.appendPlainText)
        self.pipeline_done.connect(lambda: self._message_text.appendPlainText(T("pipeline_complete")))

    def closeEvent(self, event):
        """后台任务运行时延迟关闭，避免阻塞 UI 或销毁活跃 QThread。"""
        if not self._closing:
            if not self._confirm_unsaved_changes():
                event.ignore()
                return
            self._closing = True
            self._cancel_pending_work()
        worker = self._current_worker
        if worker is not None and worker.isRunning():
            if hasattr(worker, "requestInterruption"):
                worker.requestInterruption()
            if not self._close_pending:
                self._close_pending = True
                worker.finished.connect(
                    lambda *_args, active=worker: self._complete_deferred_close(active)
                )
                worker.error.connect(
                    lambda *_args, active=worker: self._complete_deferred_close(active)
                )
                # 多数 Worker 为 ``finished = Signal(object)``，覆盖了 QThread
                # 原生无参 finished 信号；因此必须轮询运行状态作为关闭兜底。
                QTimer.singleShot(50, lambda active=worker: self._complete_deferred_close(active))
            event.ignore()
            self.statusbar.set_status("后台任务结束后将自动关闭")
            return
        self._save_ui_state()
        super().closeEvent(event)

    def _set_screen_aware_default_size(self) -> None:
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        width = available.width() if available else 1400
        height = available.height() if available else 900
        self.setMinimumSize(min(1024, width), min(680, height))
        self.resize(min(1400, width), min(900, height))

    def _clamp_window_to_screen(self) -> None:
        screens = QApplication.screens()
        geometry = self.frameGeometry()
        screen = next((s for s in screens if s.availableGeometry().contains(geometry.center())), None)
        screen = screen or QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        if available.contains(geometry):
            return
        width = min(max(self.width(), min(1024, available.width())), available.width())
        height = min(max(self.height(), min(680, available.height())), available.height())
        self.setMinimumSize(min(1024, available.width()), min(680, available.height()))
        self.resize(width, height)
        x = min(max(geometry.x(), available.left()), available.right() - width + 1)
        y = min(max(geometry.y(), available.top()), available.bottom() - height + 1)
        self.move(x, y)

    def _restore_ui_state(self) -> None:
        if self._ui_persistence_enabled:
            geometry = self._ui_settings.value("ui/windowGeometry")
            state = self._ui_settings.value("ui/windowState")
            if geometry:
                self.restoreGeometry(geometry)
            if state:
                self.restoreState(state)
        if not self._ui_settings.contains("ui/windowState") or not self._ui_persistence_enabled:
            self.dock_bottom.hide()
            self.dock_left.hide()
        self._clamp_window_to_screen()

    def _save_ui_state(self) -> None:
        if not self._ui_persistence_enabled:
            return
        if self._focus_restore_state is not None:
            self.restoreState(self._focus_restore_state)
            self._ui_settings.setValue("ui/windowState", self.saveState())
            for dock in (self.dock_left, self.dock_right, self.dock_bottom):
                dock.hide()
        else:
            self._ui_settings.setValue("ui/windowState", self.saveState())
        self._ui_settings.setValue("ui/windowGeometry", self.saveGeometry())
        self._ui_settings.sync()

    def _cancel_pending_work(self) -> None:
        """关闭窗口时取消尚未执行的参数和流水线回调。"""
        self._run_all_chain = False
        self._noise_timer.stop()
        for timer in self._parameter_timers.values():
            timer.stop()
        self._parameter_callbacks.clear()

    def _complete_deferred_close(self, worker):
        if not self._close_pending or worker is not self._current_worker:
            return
        if worker.isRunning():
            QTimer.singleShot(50, lambda active=worker: self._complete_deferred_close(active))
            return
        if hasattr(worker, "deleteLater"):
            worker.deleteLater()
        self._current_worker = None
        self._refresh_workbench()
        self._close_pending = False
        QTimer.singleShot(0, self.close)

    # ═══════════════════════════════════════════════════════
    # 菜单栏
    # ═══════════════════════════════════════════════════════

    def _setup_menubar(self):
        mb = self.menuBar()

        # ── 文件 ──
        fm = mb.addMenu(T("menu_file"))
        fm.addAction(self._act(T("new_project"), self._new_project, "Ctrl+N"))
        fm.addAction(self._act(T("open_project"), self._open_project, "Ctrl+O"))
        fm.addAction(self._act(T("save_project"), self._save_project, "Ctrl+S"))
        fm.addAction(self._act("调查信息...", self._edit_survey_info))
        fm.addAction(self._act("导出已保存项目的复现说明...", self._export_project_manifest))
        fm.addAction(self._act("按已保存快照重算积分...", self._replay_saved_project))
        fm.addSeparator()

        # 最近打开的项目
        self._recent_menu = fm.addMenu(T("recent_projects"))

        fm.addSeparator()
        fm.addAction(self._act(T("open_config"), self._open_config, "Ctrl+Shift+O"))
        fm.addAction(self._act(T("save_config"), self._save_config, "Ctrl+Shift+S"))
        fm.addSeparator()
        fm.addAction(self._act(T("menu_export"), self._export, "Ctrl+E"))
        fm.addSeparator()
        fm.addAction(self._act(T("quit"), self.close, "Ctrl+Q"))

        # ── 编辑 ──
        em = mb.addMenu(T("menu_edit"))
        em.addAction(self._act(T("undo"), self._undo, "Ctrl+Z"))
        em.addAction(self._act(T("redo"), self._redo, "Ctrl+Y"))
        em.addSeparator()
        em.addAction(self._act(T("clear_noise"), self._clear_noise_regions))
        em.addAction(self._act(T("clear_schools"), self._clear_schools))

        # ── 显示 ──
        vm = mb.addMenu(T("menu_view"))
        vm.addAction(self._act(T("reset_view"), self._reset_view))
        vm.addAction(self._act(T("fit_view"), self._fit_view))
        self._act_sed = self._checkable(T("sed_view"), False)
        self._act_sed.toggled.connect(self._set_sed_visible)
        vm.addAction(self._act_sed)
        self._split_group = QActionGroup(self)
        self._act_vertical = self._checkable(T("sed_vertical"))
        self._act_horizontal = self._checkable(T("sed_horizontal"), False)
        for action in (self._act_vertical, self._act_horizontal):
            self._split_group.addAction(action)
            vm.addAction(action)
        self._act_vertical.toggled.connect(self._set_split_vertical)
        vm.addSeparator()
        self._act_focus_echogram = self._checkable(T("view_focus_echogram"), False)
        self._act_focus_echogram.setShortcut(QKeySequence("Ctrl+Shift+F"))
        self._act_focus_echogram.setToolTip(f"{T('view_focus_echogram')} (Ctrl+Shift+F)")
        self._act_focus_echogram.toggled.connect(self._set_focus_mode)
        vm.addAction(self._act_focus_echogram)
        vm.addAction(self._act(T("view_reset_layout"), self._reset_default_layout))
        vm.addSeparator()
        self._act_noise = self._checkable(T("show_noise_overlay"), True)
        self._act_school = self._checkable(T("show_school_overlay"), True)
        self._act_bottom = self._checkable(T("show_bottom_line"), True)
        self._act_grid = self._checkable(T("show_grid_overlay"), True)
        vm.addAction(self._act_noise)
        vm.addAction(self._act_school)
        vm.addAction(self._act_bottom)
        vm.addAction(self._act_grid)
        vm.addSeparator()

        # 语言切换子菜单
        lang_menu = vm.addMenu(T("menu_language"))
        act_zh = QAction(T("lang_zh"), self)
        act_zh.triggered.connect(lambda: self._switch_language("zh"))
        lang_menu.addAction(act_zh)
        act_en = QAction(T("lang_en"), self)
        act_en.triggered.connect(lambda: self._switch_language("en"))
        lang_menu.addAction(act_en)

        lines_menu = mb.addMenu("线段设置")
        lines_menu.addAction(self._act("线段管理...", self._show_line_manager))
        lines_menu.addAction(self._act("底线检测...", self._detect_bottom))

        data_menu = mb.addMenu("数据")
        self._data_menu_actions = {
            "sv": self._act(T("step_sv"), lambda: self._show_processing_dialog("sv")),
            "bottom": self._act(T("step_bottom"), lambda: self._show_processing_dialog("bottom")),
            "noise": self._act("噪声去除...", lambda: self._show_processing_dialog("noise")),
            "schools": self._act("鱼群检测...", lambda: self._show_processing_dialog("schools")),
            "integration": self._act("回声积分...", lambda: self._show_processing_dialog("integration")),
            "sed": self._act("SED 单体目标检测...", lambda: self._show_processing_dialog("sed")),
        }
        for action in self._data_menu_actions.values():
            data_menu.addAction(action)

        # ── 分析 ──
        am = mb.addMenu(T("menu_analysis"))
        am.addAction(self._act("质量检查", self._run_quality_check))
        am.addAction(self._act("多频分析", self._run_multifreq_analysis))
        am.addAction(self._act("Sv 统计", self._run_sv_stats))
        am.addAction(self._act("Transect 分段", self._run_transect_split))
        am.addSeparator()
        am.addAction(self._act(T("menu_export_schools"), self._export_schools))

        # ── 帮助 ──
        hm = mb.addMenu(T("menu_help"))
        hm.addAction(self._act(T("welcome_title"), self._show_welcome))
        hm.addAction(self._act(T("about"), self._show_about))

    def _update_recent_menu(self):
        from src.gui.handlers.file_handlers import _load_recent
        self._recent_menu.clear()
        recent = _load_recent()
        if hasattr(self, "_canvas_empty"):
            self._canvas_empty.refresh_recent(recent)
        if not recent:
            action = self._recent_menu.addAction(T("recent_empty"))
            action.setEnabled(False)
            return
        for path in recent:
            p = Path(path)
            action = self._recent_menu.addAction(f"{p.name}  ({p.parent})")
            action.triggered.connect(lambda checked=False, pp=path: self._open_recent(pp))

    def _update_nav_bar(self, *args):
        """渲染器视图变化 → 同步导航滑块"""
        ratio = self.echogram.get_view_ratio()
        self.nav_bar.set_view_ratio(*ratio)

    def _open_recent(self, path: str):
        """打开最近列表中的项目"""
        # 当前任务仍运行时拒绝切换，不能阻塞 UI 或丢弃 QThread 引用。
        if self._current_worker is not None and self._current_worker.isRunning():
            self.statusbar.set_status("请等待当前后台任务完成后再切换项目")
            return
        if not self._confirm_unsaved_changes():
            return
        self._current_worker = None
        try:
            from src.gui.handlers.file_handlers import _save_recent
            from src.core.ep_project import EpProject

            proj = EpProject.load(Path(path))
            all_ok, missing = proj.verify_raw_files()
            if not all_ok:
                missing_list = "\n".join(str(p) for p in missing[:20])
                QMessageBox.critical(
                    self, T("dialog_error"),
                    T("msg_project_raw_missing", files=missing_list)
                )
                return

            self.statusbar.show_progress(T("msg_loading_files", n=len(proj.raw_files)))
            worker = MergeFilesWorker(proj.raw_files, proj.config)
            worker.progress.connect(self.statusbar.set_status)
            worker.progress_num.connect(self.statusbar.set_progress_value)
            if not self._start_worker(worker, lambda ds: self._on_project_loaded(ds, proj, Path(path))):
                return
            _save_recent(str(path))
        except Exception as e:
            QMessageBox.critical(self, T("dialog_error"), f"{e}")

    def _register_dock_view_actions(self):
        """将各 Dock 的显示/隐藏切换加入视图菜单"""
        vm = None
        for a in self.menuBar().actions():
            if a.text() == T("menu_view"):
                vm = a.menu()
                break
        if vm is None:
            return
        for dock in (self.dock_left, self.dock_right, self.dock_bottom):
            vm.addAction(dock.toggleViewAction())
        self.echo_toolbar.set_panel_actions([
            dock.toggleViewAction() for dock in (self.dock_left, self.dock_right, self.dock_bottom)
        ])

    def _set_focus_mode(self, enabled: bool) -> None:
        if enabled:
            self._focus_restore_state = self.saveState()
            for dock in (self.dock_left, self.dock_right, self.dock_bottom):
                dock.hide()
            return
        if self._focus_restore_state is not None:
            self.restoreState(self._focus_restore_state)
            self._focus_restore_state = None

    def _reset_default_layout(self) -> None:
        self._act_focus_echogram.setChecked(False)
        # 恢复停靠区域和浮动状态；仅调整宽高无法修复用户拖动后的区域交换。
        for dock, area in (
            (self.dock_left, Qt.LeftDockWidgetArea),
            (self.dock_right, Qt.RightDockWidgetArea),
            (self.dock_bottom, Qt.BottomDockWidgetArea),
        ):
            dock.setFloating(False)
            self.addDockWidget(area, dock)
        self.dock_left.show()
        self.dock_right.show()
        self.dock_bottom.hide()
        self.resizeDocks([self.dock_left], [240], Qt.Horizontal)
        self.resizeDocks([self.dock_right], [360], Qt.Horizontal)
        self.resizeDocks([self.dock_bottom], [160], Qt.Vertical)
        self._set_screen_aware_default_size()
        self._clamp_window_to_screen()
        self._ui_settings.remove("ui/windowGeometry")
        self._ui_settings.remove("ui/windowState")

    def _act(self, text, slot, shortcut=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(slot)
        return a

    def _checkable(self, text, default=True):
        a = QAction(text, self)
        a.setCheckable(True)
        a.setChecked(default)
        return a

    def _refresh_line_toolbar(self):
        editable = self.line_manager.editable_lines()
        self.echo_toolbar.set_editable_lines(editable)
        combo = self.echo_toolbar.line_combo
        if combo.findData(self._active_line_id) < 0:
            self._active_line_id = combo.currentData() or "bottom"
        with QSignalBlocker(combo):
            combo.setCurrentIndex(combo.findData(self._active_line_id))
        self.property_panel.set_lines(self.line_manager, self._active_line_id)

    def _select_active_line(self, line_id: str):
        if not line_id:
            return
        self._active_line_id = line_id
        self.echogram.set_active_line(line_id)
        combo = self.echo_toolbar.line_combo
        with QSignalBlocker(combo):
            combo.setCurrentIndex(combo.findData(line_id))
        listing = self.property_panel.line_list
        for row in range(listing.count()):
            if listing.item(row).data(Qt.UserRole) == line_id:
                listing.setCurrentRow(row)
                break
        else:
            listing.setCurrentRow(-1)

    def _line_selected(self, item):
        if item and item.checkState() == Qt.Checked and item.data(Qt.UserRole) != "zero":
            self._select_active_line(item.data(Qt.UserRole))

    def _line_visibility_changed(self, item):
        line_id = item.data(Qt.UserRole)
        self.line_manager.set_visible(line_id, item.checkState() == Qt.Checked)
        self._sync_lines_to_renderer()
        self._save_file_state()

    def _manage_line(self, action):
        item = self.property_panel.line_list.currentItem()
        if not item:
            return
        line_id = item.data(Qt.UserRole)
        line = self.line_manager.get(line_id)
        try:
            if action == "rename":
                name, ok = QInputDialog.getText(self, T("line_rename"), T("line_name"), text=line.name)
                if not ok:
                    return
                self.line_manager.rename_line(line_id, name)
            elif action == "color":
                color = QColorDialog.getColor(QColor(line.color), self)
                if not color.isValid():
                    return
                self.line_manager.set_color(line_id, color.name())
            elif action == "delete":
                region = self.analysis_region
                protected = {region.upper_line_id, region.lower_line_id} if region else set()
                self.line_manager.delete_line(line_id, protected_ids=protected)
                if line_id == "bottom":
                    self._bottom_line = None
                    self._bottom_manually_edited = False
                    self._invalidate_analysis_region_cache()
                for stack in (self._undo_stack, self._redo_stack):
                    stack[:] = [entry for entry in stack if entry[0] != f"line:{line_id}"]
        except ValueError as exc:
            QMessageBox.warning(self, T("line_manage"), str(exc))
            return
        self._sync_lines_to_renderer()
        self._save_file_state()

    def _create_offset_line(self):
        dialog = OffsetLineDialog(self.line_manager, self._active_line_id, self)
        if dialog.exec():
            self._add_line(dialog.name.text(), dialog.base.currentData(),
                           dialog.offset.value(), dialog.color.text())

    def _new_line(self):
        name, ok = QInputDialog.getText(self, T("line_new"), T("line_name"))
        if ok:
            self._add_line(name, "zero", 0.0)

    def _start_draw_active_line(self):
        if self.echo_toolbar.line_combo.currentIndex() < 0:
            return
        self.echo_toolbar.mode_combo.setCurrentIndex(MouseMode.DRAW_LINE.value)
        self._current_mode = MouseMode.DRAW_LINE
        self.echogram.set_mouse_mode(MouseMode.DRAW_LINE.value)
        self.statusbar.set_status(f"绘制线段: {self.line_manager.get(self._active_line_id).name}")

    def _show_line_manager(self):
        """最小线段管理入口：新增引用偏移线，完整编辑仍保留现有底线工作流。"""
        name, accepted = QInputDialog.getText(self, "新增线段", "线段名称")
        if not accepted:
            return
        # 新线尚未加入模型，因此可以安全引用当前活动线（默认就是 Surface）。
        references = list(self.line_manager)
        labels = [line.name for line in references]
        reference_name, accepted = QInputDialog.getItem(self, "线段基准", "参考线", labels, 0, False)
        if not accepted:
            return
        offset, accepted = QInputDialog.getDouble(self, "线段偏移", "偏移 (m；正数向下)", 0.0, -10000, 10000, 2)
        if not accepted:
            return
        reference = next(line for line in references if line.name == reference_name)
        self._add_line(name, reference.id, offset)

    def _add_line(self, name, reference_id, offset, color=None):
        existing_ids = {line.id for line in self.line_manager}
        suffix = len(existing_ids)
        line_id = f"line_{suffix}"
        while line_id in existing_ids:
            suffix += 1
            line_id = f"line_{suffix}"
        try:
            self.line_manager.add_line(
                line_id, name, reference_id=reference_id, offset_m=offset, color=color
            )
        except ValueError as exc:
            QMessageBox.warning(self, T("line_manage"), str(exc))
            return
        self._active_line_id = line_id
        self._sync_lines_to_renderer()
        self._save_file_state()

    def _show_display_settings(self):
        from src.gui.display_settings_dialog import DisplaySettingsDialog

        dialog = DisplaySettingsDialog(
            self.display_settings["colormap"],
            self.display_settings["vmin"],
            self.display_settings["vmax"],
            self,
        )
        dialog.settings_applied.connect(self._apply_display_settings)
        dialog.show()
        self._display_settings_dialog = dialog

    def _show_analysis_region_dialog(self):
        """选择分析区域的上下边界，并使后续分析立即使用新范围。"""
        from src.gui.analysis_region_dialog import AnalysisRegionDialog

        lines = [(line.id, line.name) for line in self.line_manager if line.visible]
        if len(lines) < 2:
            QMessageBox.warning(self, T("dialog_warning"), "请先创建或检测至少两条线段。")
            return
        region = self.analysis_region
        dialog = AnalysisRegionDialog(
            lines,
            upper_line_id=(region.upper_line_id if region else LineManager.SURFACE_ID),
            lower_line_id=(region.lower_line_id if region else LineManager.BOTTOM_ID),
            parent=self,
        )
        dialog.region_applied.connect(self._apply_analysis_region)
        dialog.show()
        self._analysis_region_dialog = dialog

    def _apply_analysis_region(self, upper_line_id: str, lower_line_id: str):
        region = AnalysisRegion(upper_line_id, lower_line_id)
        if self.analysis_region == region and self._analysis_region_enabled:
            return
        self.analysis_region = region
        self._analysis_region_enabled = True
        self.echogram.set_analysis_region_enabled(True)
        self._invalidate_analysis_region_cache()
        self._apply_analysis_region_to_ds()

    def _apply_display_settings(self, colormap: str, vmin: float, vmax: float):
        new_settings = {
            "colormap": colormap,
            "vmin": float(vmin),
            "vmax": float(vmax),
        }
        changed = new_settings != self.display_settings
        self.display_settings = new_settings
        if changed:
            self._mark_project_dirty()
        self.echogram.set_colormap(colormap, float(vmin), float(vmax))
        self.property_panel.display.set_values(colormap, vmin, vmax)
        self.echo_toolbar.set_display_values(colormap, vmin, vmax)

    def _show_processing_dialog(self, kind: str):
        """ESP3：跳到右栏对应任务页，不再弹窗夺走参数控件。"""
        if self._ds_Sv is None:
            QMessageBox.warning(self, T("dialog_warning"), T("msg_load_data_first"))
            return
        if self._current_worker is not None and self._current_worker.isRunning():
            self.statusbar.set_status("请等待当前后台任务完成后再执行新的数据处理")
            return
        self.dock_right.show()
        self.dock_right.raise_()
        self.property_panel.show_task(kind)

    # ═══════════════════════════════════════════════════════
    # UI 布局
    # ═══════════════════════════════════════════════════════

    def _setup_ui(self):
        self.std_toolbar = self.echo_toolbar = MainToolBar(self)
        self.addToolBar(self.echo_toolbar)

        # ── 统计对话框 ──
        self.stats_dialog = StatsDialog(self)

        # ── 状态栏 ──
        self.statusbar = MainStatusBar(self)
        self.setStatusBar(self.statusbar)

        # ── 中央：Echogram + 底部导航滑块 ──
        self.echogram = EchogramRenderer()
        self.nav_bar = EchogramNavBar()
        self.view_tabs = QTabWidget()
        self.view_tabs.setDocumentMode(True)
        self.view_tabs.setUsesScrollButtons(True)
        self.view_tabs.setObjectName("documentTabs")
        central_widget = QWidget()
        central_layout = QVBoxLayout(central_widget)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        self.view_tabs.tabBar().hide()
        self.plot_card = EchogramPlotCard(self.echogram, probe_reader=self._on_probe_moved)
        self._syncing_dual_view = False
        self.sed_echogram = SedEchogramRenderer()
        self.sed_plot_card = SedEchogramPlotCard(self.sed_echogram)
        self.sed_plot_card.close_requested.connect(lambda: self._act_sed.setChecked(False))
        self.echogram_splitter = QSplitter(Qt.Vertical)
        self.echogram_splitter.setChildrenCollapsible(False)
        self.echogram_splitter.addWidget(self.plot_card)
        self.echogram_splitter.addWidget(self.sed_plot_card)
        self.sed_plot_card.hide()
        central_layout.addWidget(self.echogram_splitter, 1)
        self._canvas_empty = EmptyStateWidget()
        self._canvas_empty.import_clicked.connect(self._new_project)
        self._canvas_empty.open_project_clicked.connect(self._open_project)
        self._canvas_empty.recent_project_clicked.connect(self._open_recent)
        self._update_recent_menu()
        central_layout.addWidget(self._canvas_empty, 1, Qt.AlignCenter)
        self._set_canvas_has_data(False)
        central_layout.addWidget(self.nav_bar)
        self.view_tabs.addTab(central_widget, T("view_tab", n=1))
        self.setCentralWidget(self.view_tabs)

        # ── 左侧 Dock：变量列表面板 ──
        from src.gui.left_panel import LeftPanel
        self.left_panel = LeftPanel()
        self.variable_list = self.left_panel.variable_list

        self.dock_left = QDockWidget(T("fileset_ctrl_title"), self)
        self.dock_left.setObjectName("dockVariables")
        self.dock_left.setWidget(self.left_panel)
        self.dock_left.setFeatures(
            QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable
        )
        self.addDockWidget(Qt.LeftDockWidgetArea, self.dock_left)

        # ── 右侧 Dock：属性面板 ──
        self.property_panel = PropertyPanel()
        self.property_panel.configure_summary_view()
        self._apply_display_settings(**self.display_settings)
        self.dock_right = QDockWidget(T("dock_properties"), self)
        self.dock_right.setObjectName("dockProperties")
        self.dock_right.setWidget(self.property_panel)
        self.dock_right.setFeatures(
            QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable
        )
        self.addDockWidget(Qt.RightDockWidgetArea, self.dock_right)

        # ── 底部 Dock：区域浏览器 + 消息日志 tab ──
        self.region_browser = RegionBrowserWidget()
        self.region_table = self.region_browser.table  # 兼容现有引用
        self._setup_message_log()

        bottom_tabs = QTabWidget()
        bottom_tabs.addTab(self.region_browser, T("bottom_region_tab"))
        bottom_tabs.addTab(self._message_panel, T("bottom_messages_tab"))
        self._bottom_tabs = bottom_tabs

        self.dock_bottom = QDockWidget(T("region_school"), self)
        self.dock_bottom.setObjectName("dockRegions")
        self.dock_bottom.setWidget(bottom_tabs)
        self.dock_bottom.setFeatures(
            QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable
        )
        self.addDockWidget(Qt.BottomDockWidgetArea, self.dock_bottom)
        self.region_browser.region_added.connect(self._show_bottom_on_first_region)

        # 默认尺寸：左 240px，右 360px，底部 160px
        self.resizeDocks([self.dock_left], [240], Qt.Horizontal)
        self.resizeDocks([self.dock_right], [360], Qt.Horizontal)
        self.resizeDocks([self.dock_bottom], [160], Qt.Vertical)

    def _show_workspace_view(self):
        self._set_canvas_has_data(True)

    def _set_canvas_has_data(self, has_data: bool) -> None:
        self._canvas_empty.setVisible(not has_data and not self._act_sed.isChecked())
        self.echogram_splitter.setVisible(has_data or self._act_sed.isChecked())
        self.plot_card.setVisible(has_data)
        self.nav_bar.setVisible(has_data)

    def _show_bottom_on_first_region(self) -> None:
        self._bottom_tabs.setCurrentIndex(0)
        self.dock_bottom.show()

    # ═══════════════════════════════════════════════════════
    # 消息日志（线程安全）
    # ═══════════════════════════════════════════════════════

    def _setup_message_log(self):
        """创建消息日志面板 + 线程安全的 logging handler"""
        self._message_panel = QWidget()
        msg_layout = QVBoxLayout(self._message_panel)
        msg_layout.setContentsMargins(0, 0, 0, 0)
        msg_layout.setSpacing(2)

        btn_clear = QPushButton(T("messages_clear"))
        btn_clear.clicked.connect(lambda: self._message_text.clear())
        msg_layout.addWidget(btn_clear)

        self._message_text = QPlainTextEdit()
        self._message_text.setReadOnly(True)
        self._message_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._message_text.setMaximumBlockCount(5000)
        msg_layout.addWidget(self._message_text, 1)

        # 线程安全：通过 Qt 信号桥接后台线程的日志
        handler = _QtLogHandler()
        handler.log_record.connect(self._message_text.appendPlainText)
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"))
        fish_logger = logging.getLogger("fish_acoustics")
        fish_logger.setLevel(logging.INFO)
        fish_logger.addHandler(handler)

    # ═══════════════════════════════════════════════════════
    # 信号连接
    # ═══════════════════════════════════════════════════════

    def _connect_signals(self):
        self.left_panel.workflow_requested.connect(self._on_workflow_requested)
        # 标准工具栏
        self.std_toolbar.open_clicked.connect(self._new_project)
        self.std_toolbar.open_project_clicked.connect(self._open_project)
        self.std_toolbar.export_clicked.connect(self._export)
        self.echo_toolbar.undo_clicked.connect(self._undo)
        self.echo_toolbar.redo_clicked.connect(self._redo)
        self.echo_toolbar.run_clicked.connect(self._run_all)
        self.echo_toolbar.colormap_changed.connect(self._on_toolbar_colormap_changed)
        self.plot_card.variable_switched.connect(self._on_sv_variable_switched)
        self.echogram.data_changed.connect(self._on_canvas_data_changed)
        self.echogram.targets_changed.connect(self._set_sed_targets)
        self.echogram.lines_changed.connect(self._sync_sed_lines)
        for source, peer in ((self.echogram, self.sed_echogram),
                             (self.sed_echogram, self.echogram)):
            source.zoom_changed.connect(
                lambda x, y, src=source, dst=peer: self._sync_dual_view(src, dst)
            )
            source.cursor_data_moved.connect(
                lambda ping, sample, dst=peer: self._link_cursor(dst, ping, sample)
            )
            source.cursor_left.connect(peer.set_linked_crosshair)

        # Echogram 工具栏
        self.echo_toolbar.mode_changed.connect(self._on_mode_changed)
        self.echo_toolbar.mode_changed.connect(lambda m: self.echogram.set_mouse_mode(m.value))
        self.echo_toolbar.line_selected.connect(self._select_active_line)
        self.echo_toolbar.draw_line_requested.connect(self._start_draw_active_line)
        self.echo_toolbar.reset_view_clicked.connect(self._reset_view)
        self.echo_toolbar.fit_view_clicked.connect(self._fit_view)
        self._act_noise.toggled.connect(
            lambda visible: self.echogram.set_overlay_visible("noise", visible)
        )
        self._act_school.toggled.connect(
            lambda visible: self.echogram.set_overlay_visible("school", visible)
        )
        self._act_bottom.toggled.connect(
            lambda visible: self.echogram.set_overlay_visible("bottom", visible)
        )
        self._act_grid.toggled.connect(
            lambda visible: self.echogram.set_overlay_visible("grid", visible)
        )
        self._act_grid.toggled.connect(
            lambda visible: self.property_panel.display.chk_grid_overlay.setChecked(visible)
        )
        display = self.property_panel.display
        display.grid_overlay_toggled.connect(self._act_grid.setChecked)
        display.display_params_changed.connect(self._on_display_params_changed)
        display.grid_alpha_changed.connect(self.echogram.set_grid_alpha)
        display.grid_labels_toggled.connect(self.echogram.set_grid_labels_visible)
        display.line_widths_changed.connect(self.echogram.set_line_widths)
        display.line_widths_changed.connect(self.sed_echogram.set_line_widths)
        if self._ui_persistence_enabled:
            display.bind_settings(self._ui_settings)

        # Echogram 交互
        self.echogram.mouse_moved.connect(self.statusbar.set_coords)
        self.echogram.region_selected.connect(self._on_region_selected)
        self.echogram.line_edited.connect(self._on_line_edited)
        self.echogram.line_undo_recorded.connect(self._on_line_undo_recorded)
        self.echogram.line_undone.connect(self._on_renderer_line_undone)
        self.echogram.line_redone.connect(self._on_renderer_line_redone)
        self.echogram.sv_at_cursor.connect(self.statusbar.set_sv)
        self.echogram.zoom_changed.connect(self.statusbar.set_zoom_info)
        self.echogram.zoom_changed.connect(self._update_nav_bar)

        # 导航滑块
        self.nav_bar.view_moved.connect(self.echogram.set_view_ratio)

        # 右键菜单信号
        self.echogram.surface_line_requested.connect(self._on_surface_line_dialog)
        self.echogram.analysis_region_requested.connect(self._show_analysis_region_dialog)
        self.echogram.analysis_region_toggle.connect(self._on_analysis_region_toggle)
        self.echogram.display_settings_requested.connect(self._show_display_settings)
        self.echogram.noise_removal_requested.connect(lambda: self._show_processing_dialog("noise"))
        self.echogram.school_detection_requested.connect(lambda: self._show_processing_dialog("schools"))
        self.echogram.integration_requested.connect(lambda: self._show_processing_dialog("integration"))
        self.echogram.real_sed_requested.connect(lambda: self._show_processing_dialog("sed"))
        self.echogram.re_detect_bottom.connect(self._detect_bottom)
        self.echogram.update_bottom_requested.connect(self._on_update_bottom)
        panel = self.property_panel
        panel.line_list.currentItemChanged.connect(self._line_selected)
        panel.line_list.itemChanged.connect(self._line_visibility_changed)
        panel.line_buttons["new"].clicked.connect(self._new_line)
        for key in ("rename", "color", "delete"):
            panel.line_buttons[key].clicked.connect(lambda checked=False, k=key: self._manage_line(k))
        for key, callback in (
            ("local", self._redetect_local_bottom),
            ("fill", self._edit_line_segment),
            ("erase", lambda: self._edit_line_segment(erase=True)),
            ("offset", self._create_offset_line),
            ("export", self._export_bottom_csv),
        ):
            button = panel.line_buttons[key]
            button.clicked.connect(callback)
            label = T("line_create_offset") if key == "offset" else button.text()
            if key == "export":
                label = T("line_export") + "..."
            self.echogram.line_actions.append(self._act(label, button.click))

        # 属性面板（处理参数）
        # 参数控件仅作为内部配置来源，修改控件本身不再自动启动 Worker。
        self.property_panel.noise_params_changed.connect(self._on_noise_params_changed)
        self.property_panel.bottom_params_changed.connect(self._on_bottom_params_changed)
        self.property_panel.school_params_changed.connect(self._on_school_params_changed)
        self.property_panel.integration_params_changed.connect(self._on_integration_params_changed)
        self.property_panel.real_sed_params_changed.connect(self._on_real_sed_params_changed)
        self.property_panel.processing.combo_channel.currentIndexChanged.connect(
            self._on_channel_selected
        )
        self.property_panel.processing.chk_noise_enabled.stateChanged.connect(
            self._on_noise_policy_changed
        )
        self.property_panel.detect_schools_clicked.connect(self._detect_schools)
        self.property_panel.apply_current_clicked.connect(self._apply_noise_params)
        self.property_panel.apply_all_clicked.connect(self._apply_all_params)
        self.property_panel.stats_clicked.connect(self._show_stats)
        self.property_panel.surface_line_changed.connect(self._on_surface_line_changed)
        self.property_panel.quality_check_clicked.connect(self._run_quality_check)
        self.property_panel.multifreq_clicked.connect(self._run_multifreq_analysis)
        self.property_panel.sv_stats_clicked.connect(self._run_sv_stats)
        self.property_panel.transect_split_clicked.connect(self._run_transect_split)
        self.property_panel.integration_clicked.connect(self._run_integration)
        self.property_panel.real_sed_clicked.connect(self._run_real_sed)
        self.property_panel.detect_bottom_clicked.connect(self._detect_bottom)
        self.property_panel.draw_bottom_clicked.connect(self._start_draw_bottom)
        self.property_panel.update_bottom_clicked.connect(self._on_update_bottom)
        self.property_panel.export_clicked.connect(self._export)
        self.property_panel.integration_requested.connect(self._show_integration_results)
        self._refresh_line_toolbar()

        # 变量列表
        self.variable_list.variable_selected.connect(self._on_variable_selected)

        # 区域面板（信号通过 RegionBrowserWidget 转发）
        self.region_browser.region_deleted.connect(self._on_region_deleted)

        self._set_overlay_actions_enabled(False)

    def _show_integration_results(self) -> None:
        self.dock_right.show()
        self.property_panel.show_task("integration")

    # ═══════════════════════════════════════════════════════
    # 配置
    # ═══════════════════════════════════════════════════════

    def _apply_default_config(self):
        self._config = {
            "processing": {
                "sonar_model": "EK80",
                "noise_removal": {
                    "ping_num": 5, "range_sample_num": 10,
                    "SNR_threshold": "3.0dB",
                },
                "bottom_detection": {
                    "method": "enhanced", "threshold": -40.0,
                    "offset_m": 0.5, "bin_skip_from_surface": 50,
                    "peak_threshold": -40.0, "discrimination_threshold": -50.0,
                    "saturation_threshold": -60.0,
                    "validation_window": 15, "validation_threshold": 3.0,
                    "smoothing_window": 11,
                    "search_min": 10.0, "window_len": 11, "backstep": 35.0,
                },
            },
            "school_detection": {
                "method": "advanced", "thr": -55.0,
                "mincan": [3, 10], "maxlink": [3, 15], "minsho": [3, 15],
                "min_threshold": -60.0, "max_depth_distance": 0.1,
                "max_ping_distance": 1, "max_time_gap": 20,
                "min_shoal_pings": 3, "min_shoal_height": 0.5,
            },
            "integration": {
                "esu_type": "pings", "esu_size": 500,
                "layer_width": 5.0, "min_threshold": -70.0,
                "max_threshold": 0.0, "ts_default": -30.0,
            },
            "output": {
                "dir": "outputs",
                "formats": ["netcdf", "csv"],
            },
        }

    # ═══════════════════════════════════════════════════════
    # 语言切换 & 关于
    # ═══════════════════════════════════════════════════════

    def _switch_language(self, lang: str):
        """切换语言（需要重启应用生效）"""
        set_language(lang)
        QMessageBox.information(self, T("dialog_info"), T("lang_switch_prompt"))

    def _show_welcome(self):
        """启动时由空状态页提供入口，帮助菜单仍可打开完整的最近项目列表。"""
        from src.gui.handlers.file_handlers import _load_recent
        from src.gui.welcome_dialog import WelcomeDialog

        dialog = WelcomeDialog(_load_recent(), self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.new_project_requested.connect(self._new_project)
        dialog.open_project_requested.connect(self._open_project)
        dialog.recent_project_requested.connect(self._open_recent)
        dialog.show()

    def _show_about(self):
        QMessageBox.about(self, T("about_title"), T("about_html"))

    def _on_worker_error(self, msg):
        self._run_all_chain = False
        self.statusbar.hide_progress()
        summary = next((line.strip() for line in reversed(msg.splitlines()) if line.strip()), msg)
        self.statusbar.set_status(f"{T('dialog_error')}: {summary[:180]}")
        self._append_error_message(msg)

    def _release_worker(self, worker) -> None:
        """在线程真正停止后释放引用，避免连续处理积累后台线程对象。"""
        if worker is not self._current_worker:
            return
        if hasattr(worker, "isRunning") and worker.isRunning():
            QTimer.singleShot(50, lambda active=worker: self._release_worker(active))
            return
        if self._close_pending:
            self._complete_deferred_close(worker)
            return
        if hasattr(worker, "deleteLater"):
            worker.deleteLater()
        self._current_worker = None
        self.statusbar.set_step("")
        if hasattr(self, "property_panel"):
            self.property_panel.processing.setEnabled(True)
        self._refresh_workbench()

    def _connect_latest_worker(self, worker, finished=None):
        """只接受当前 Worker 的结果，避免旧参数任务覆盖新结果。"""
        if finished is not None:
            def on_finished(result, w=worker):
                if w is not self._current_worker:
                    return
                try:
                    if not self._closing:
                        finished(result)
                        self._refresh_workbench()
                finally:
                    self._release_worker(w)

            worker.finished.connect(on_finished)

        def on_error(msg, w=worker):
            if w is not self._current_worker:
                return
            try:
                if not self._closing:
                    self._on_worker_error(msg)
            finally:
                self._release_worker(w)

        worker.error.connect(on_error)

    def _start_worker(self, worker, finished=None) -> bool:
        """启动唯一后台任务，避免并发 Worker 覆盖当前任务引用。"""
        if self._closing:
            return False
        current = self._current_worker
        if current is not None and current.isRunning():
            self.statusbar.hide_progress()
            self.statusbar.set_status("请等待当前后台任务完成后再执行新的数据处理")
            return False
        if current is not None:
            self._release_worker(current)
        self._current_worker = worker
        if hasattr(self, "property_panel"):
            self.property_panel.processing.setEnabled(False)
        self._connect_latest_worker(worker, finished)
        worker.start()
        self._refresh_workbench()
        return True

    def _schedule_parameter_apply(self, name: str, callback, interval_ms: int = 500) -> None:
        """防抖调度单个功能参数，避免连续拖动启动多个 Worker。"""
        timer = self._parameter_timers.get(name)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            self._parameter_timers[name] = timer
            timer.timeout.connect(lambda n=name: self._run_scheduled_parameter(n))
        timer.setInterval(interval_ms)
        self._parameter_callbacks[name] = callback
        timer.start()

    def _run_scheduled_parameter(self, name: str) -> None:
        if self._closing:
            return
        callback = self._parameter_callbacks.get(name)
        if callback is not None:
            callback()

    def _mark_results_stale(self, *names: str) -> None:
        self._stale_results.update(names)
        self._mark_project_dirty()
        labels = {"noise": "去噪", "bottom": "底线", "schools": "鱼群", "integration": "积分", "real_sed": "SED"}
        text = "、".join(labels.get(name, name) for name in names)
        if text:
            self.statusbar.set_status(f"参数已变更：{text}结果需要重新计算")
        self._refresh_workbench()

    def _ensure_result_exportable(self, *names: str) -> bool:
        """阻止过期或不完整分析结果进入正式文件导出。"""
        blocked = set(names) & (self._stale_results | self._incomplete_results)
        if self._input_incomplete and names:
            reason = "当前项目包含未确认接受的 RAW 文件失败，分析成果不能正式导出。"
        elif blocked:
            labels = {"noise": "去噪", "bottom": "底线", "schools": "鱼群", "integration": "积分", "real_sed": "SED"}
            reason = "以下结果已过期或不完整，请重算后再导出：" + "、".join(
                labels.get(name, name) for name in sorted(blocked)
            )
        else:
            return True
        QMessageBox.warning(self, T("dialog_warning"), reason)
        return False

    def _refresh_workbench(self):
        """展示实际分析范围和状态，不把参数设置视为计算完成。"""
        if not hasattr(self, "left_panel"):
            return
        ds = self._ds_Sv
        worker = self._current_worker
        busy = worker is not None and worker.isRunning()
        self.echo_toolbar._run_act.setEnabled(not busy and ds is not None)
        path = getattr(self, "_current_project_path", None)
        self.echo_toolbar.set_project_name(Path(path).name if path else "")
        self.plot_card.set_analysis_region(
            self._surface_depth_m if ds is not None and self._analysis_region_enabled else None
        )
        labels = {"noise": "去噪", "bottom": "底线", "schools": "鱼群", "integration": "积分", "real_sed": "SED"}
        cfg = (self._config or {}).get("integration", {})
        details = ""
        if ds is not None:
            channel = str(ds.channel.values[0]) if "channel" in ds.coords else "单通道"
            variable = "Sv_corrected" if "Sv_corrected" in ds else "Sv"
            region = "已限定分析区域" if self._analysis_region_enabled else "全水柱（积分仍应用表线深度）"
            details = (f"分析通道：{channel}\n分析变量：{variable} · {region}\n"
                       f"EDSU：{cfg.get('esu_size', 500)} {cfg.get('esu_type', 'pings')} · 层宽 {cfg.get('layer_width', 5)} m")
        self.left_panel.update_survey(
            getattr(self, "_current_raw_files", ()), self._config, has_data=ds is not None,
            busy=busy,
            project_path=getattr(self, "_current_project_path", None),
            has_results=self._integration_df is not None or self._schools_df is not None,
            stale_results=[labels.get(k, k) for k in sorted(self._stale_results)], status_text=details,
        )

    def _on_workflow_requested(self, action):
        callbacks = {"import": self._new_project, "quality": self._run_quality_check,
                     "region": self._show_analysis_region_dialog,
                     "integration": lambda: self._show_processing_dialog("integration"),
                     "save": self._save_project, "survey": self._edit_survey_info}
        callbacks[action]()

    def _edit_survey_info(self):
        reservoir = (self._config or {}).get("reservoir")
        if not isinstance(reservoir, dict):
            reservoir = {}
        initial_name = str(reservoir.get("name") or "淡水调查").strip()
        initial_region = str(reservoir.get("region", "")).strip()
        name, ok = QInputDialog.getText(self, "调查信息", "调查名称：", text=initial_name)
        if not ok or not name.strip():
            return
        region, ok = QInputDialog.getText(self, "调查信息", "水域 / 调查地点：", text=initial_region)
        if not ok:
            return
        new_name = name.strip()
        new_region = region.strip()
        if new_name == initial_name and new_region == initial_region:
            return
        if self._config is None:
            self._config = {}
        self._config.setdefault("reservoir", {}).update(name=new_name, region=new_region)
        self._mark_project_dirty()
        self._refresh_workbench()

    def _export_project_manifest(self):
        from PySide6.QtWidgets import QFileDialog
        from src.core.ep_project import EpProject
        path = getattr(self, "_current_project_path", None)
        if not path:
            QMessageBox.information(self, "复现说明", "请先保存项目；说明对应磁盘上的已保存快照。")
            return
        output, _ = QFileDialog.getSaveFileName(self, "导出已保存快照说明", str(Path(path).with_suffix(".json")), "JSON (*.json)")
        if output:
            try:
                EpProject.load(Path(path)).export_manifest(Path(output))
                self.statusbar.set_status(f"已导出已保存快照说明：{output}")
            except Exception as exc:
                self._append_error_message(str(exc))

    def _replay_saved_project(self):
        from datetime import datetime
        from PySide6.QtWidgets import QFileDialog
        from src.gui.workers import ReplayProjectWorker
        path = getattr(self, "_current_project_path", None)
        if not path:
            QMessageBox.information(self, "快照重算", "请先保存项目。重算使用已保存的参数和区域，结果写入独立目录。")
            return
        parent = QFileDialog.getExistingDirectory(self, "选择重算结果父目录（将创建独立子目录）")
        if not parent:
            return
        output = Path(parent) / f"replay-{datetime.now():%Y%m%d-%H%M%S-%f}"
        worker = ReplayProjectWorker(path, output)
        worker.progress.connect(self.statusbar.set_status)
        self._start_worker(worker, lambda result: self.statusbar.set_status(f"快照积分重算完成：{result}"))

    def _append_error_message(self, msg: str) -> None:
        """将后台错误写入可滚动消息面板，不阻塞主窗口。"""
        if not hasattr(self, "_message_text"):
            return
        self._message_text.appendPlainText(msg.rstrip())
        self._bottom_tabs.setCurrentIndex(1)
        self.dock_bottom.show()

    def _on_toolbar_colormap_changed(self, cmap: str, vmin: float, vmax: float) -> None:
        self._apply_display_settings(cmap, vmin, vmax)

    def _on_display_params_changed(self, cmap: str, vmin: float, vmax: float) -> None:
        self._apply_display_settings(cmap, vmin, vmax)

    def _set_overlay_actions_enabled(self, enabled: bool) -> None:
        """无数据时禁用结果开关，导入成功后恢复可用。"""
        for action in (self._act_noise, self._act_school, self._act_bottom, self._act_grid):
            action.setEnabled(enabled)
        if not enabled:
            # 无数据时网格开关保持可用性一致，但数据本身已清除
            self.property_panel.display.chk_grid_overlay.setEnabled(True)

    # ═══════════════════════════════════════════════════════
    # 文件操作 — 批量导入
    # ═══════════════════════════════════════════════════════

    # -- Mixin methods split into handlers/ modules --
    # FileMixin:       file import, batch, cache, switch, variable list
    # ProcessingMixin:  Sv, noise, bottom, schools, integration
    # AnalysisMixin:    quality, multifreq, single target, Sv stats, transect
    # InteractionMixin: mouse, region, undo/redo, view, export
