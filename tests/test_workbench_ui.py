"""工作台交互契约：全部配置与历史记录保存在临时目录。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_OPENGL", "software")

import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import Qt, QSettings
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QDockWidget, QToolBar

from src.gui import i18n
from src.gui.i18n import T
from src.gui.handlers import file_handlers
from src.gui.main_window import MainWindow
from src.gui.navigation_bar import EchogramNavBar
from src.gui.stats_dialog import StatsDialog


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, monkeypatch, tmp_path):
    # 测试永不读取真实 QSettings 或最近项目文件。
    from src.gui import property_panel

    settings_file = tmp_path / "settings.ini"
    monkeypatch.setattr(property_panel, "QSettings", lambda *args: QSettings(str(settings_file), QSettings.IniFormat))
    monkeypatch.setattr(file_handlers, "RECENT_FILE", tmp_path / "recent.json")
    previous_language = i18n.get_language()
    i18n.set_language("zh")
    win = MainWindow()
    win.resize(1100, 700)
    win.show()
    app.processEvents()
    yield win
    win.close()
    app.processEvents()
    i18n.set_language(previous_language)


def test_single_toolbar_signals_and_sv_limit(window):
    assert len(window.findChildren(QToolBar)) == 1
    assert window.echo_toolbar.mode_combo is not None
    assert window.echo_toolbar.cmap_combo is not None
    modes, maps = [], []
    window.echo_toolbar.mode_changed.connect(modes.append)
    window.echo_toolbar.colormap_changed.connect(lambda *values: maps.append(values))
    window.echo_toolbar.mode_combo.setCurrentIndex(1)
    window.echo_toolbar.cmap_combo.setCurrentText("viridis")
    window.echo_toolbar.slider_vmin.setValue(0)
    window.echo_toolbar.slider_vmax.setValue(-100)
    assert modes and modes[-1].value == 1
    assert maps and maps[-1][1] < maps[-1][2]
    assert window.echo_toolbar.slider_vmin.value() < window.echo_toolbar.slider_vmax.value()


def test_toolbar_display_button_summary_and_export_label(window):
    """显示按钮摘要随色标刷新，导出按钮保留文字标签。"""
    bar = window.echo_toolbar
    assert "·" in bar._display_button.text()
    assert bar._display_button.text().endswith("▾")
    assert bar._display_button.minimumWidth() == 128
    assert "dB" in bar._display_button.text()
    # 摘要按钮不得无限膨胀：色标名 + 区间 + 单位 + 箭头，上限 320px
    assert bar._display_button.sizeHint().width() <= 320
    export_actions = [a for a in bar.actions() if a.text() == T("toolbar_export")]
    assert export_actions, "导出按钮必须保留文字标签"
    assert bar.widgetForAction(export_actions[0]).toolButtonStyle() != Qt.ToolButtonIconOnly


def test_docks_toggle_without_recreating_panels(window):
    # 按预览图 B：右 dock 默认展开，左/下 dock 默认收起
    docks = (window.dock_left, window.dock_right, window.dock_bottom)
    assert not window.dock_left.isVisible()
    assert not window.dock_bottom.isVisible()
    assert window.dock_right.isVisible()
    original_panel = window.property_panel
    original_variables = window.variable_list
    original_panel.processing.spin_ping_num.setValue(17)
    original_variables.add_variable("Sv", np.arange(4))
    # 先把右 dock 收起，让三个 dock 都从隐藏态起测开关
    window.dock_right.toggleViewAction().trigger()
    for dock in docks:
        assert isinstance(dock, QDockWidget)
        dock.toggleViewAction().trigger()
        assert dock.isVisible() and dock.toggleViewAction().isChecked()
        dock.toggleViewAction().trigger()
        assert not dock.isVisible() and not dock.toggleViewAction().isChecked()
    assert window.property_panel is original_panel
    assert window.variable_list is original_variables
    assert original_panel.processing.spin_ping_num.value() == 17
    np.testing.assert_array_equal(original_variables.get_variable("Sv"), np.arange(4))


def test_shortcuts_unique_and_correct(window):
    shortcuts = [action.shortcut().toString() for action in window.findChildren(QAction) if not action.shortcut().isEmpty()]
    assert len(shortcuts) == len(set(shortcuts))
    for shortcut in ("Ctrl+O", "Ctrl+Shift+O", "Ctrl+I", "F5"):
        assert QKeySequence(shortcut).toString() in shortcuts


def test_i18n_has_both_languages_without_raw_keys(window):
    for language in ("zh", "en"):
        i18n.set_language(language)
        for key in ("fileset_ctrl_title", "fileset_default_name"):
            assert i18n.T(key) != key
        assert window.dock_left.windowTitle() not in ("fileset_ctrl_title", "fileset_default_name")


def test_empty_to_workspace_and_navigation_orientation(window):
    assert window.centralWidget() is not None
    data = np.arange(1200, dtype=float).reshape(120, 10)
    window.nav_bar.set_thumbnail(data)
    assert isinstance(window.nav_bar, EchogramNavBar)
    assert window.nav_bar._thumb is not None
    assert window.nav_bar._thumb.shape[1] > window.nav_bar._thumb.shape[0]
    assert window.nav_bar._thumb.size > 0
    window._show_workspace_view()
    assert window.echogram.isVisible()


def test_overlay_actions_drive_renderer(window):
    noise = np.ones((3, 4), dtype=bool)
    schools = np.ones((3, 4), dtype=bool)
    bottom = np.array([1, 2, 3], dtype=float)
    window._noise_mask_manual = noise
    window._schools_mask = schools
    window._bottom_line = bottom
    window.echogram.set_noise_mask(noise)
    window.echogram.set_school_mask(schools)
    window.echogram.set_bottom_line(bottom)
    for action, field, expected in (
        (window._act_noise, "_noise_mask", noise),
        (window._act_school, "_school_mask", schools),
        (window._act_bottom, "_bottom_line", bottom),
    ):
        action_name = field.split("_")[1]
        action.setChecked(False)
        assert not window.echogram._overlay_visibility[action_name]
        np.testing.assert_array_equal(getattr(window.echogram, field), expected)
        action.setChecked(True)
        assert window.echogram._overlay_visibility[action_name]
        np.testing.assert_array_equal(getattr(window.echogram, field), expected)


def test_stats_integration_and_sed_export(app, monkeypatch):
    dialog = StatsDialog()
    assert dialog.integration_table.columnCount() == 9
    assert len([dialog.integration_table.horizontalHeaderItem(i) for i in range(9)]) == 9
    assert dialog.tabs.count() == 3
    sent = []
    monkeypatch.setattr(dialog, "_export_dataframe", lambda df, title: sent.append((df, title)))
    df = pd.DataFrame({"n_targets": [2]})
    dialog.update_real_sed(df)
    dialog.tabs.setCurrentIndex(2)
    dialog._on_export_clicked()
    assert sent and sent[0][0] is df
    dialog.close()


def test_run_all_with_cached_sv_and_no_echodata(window, monkeypatch):
    import xarray as xr

    window._echodata = None
    window._ds_Sv = xr.Dataset({"Sv": (("ping_time", "range_sample"), np.zeros((3, 4)))})
    called = []
    monkeypatch.setattr(window, "_apply_noise_params", lambda: called.append("noise"))
    monkeypatch.setattr(window, "_compute_sv", lambda: called.append("sv"))
    window._run_all()
    assert called == ["noise"]
    assert window._run_all_chain


def test_window_and_statusbar_fit_small_screen(window):
    assert window.minimumSize().width() <= 1024
    assert window.minimumSize().height() <= 680
    assert window.statusbar.minimumSizeHint().width() <= 800
    assert window.statusbar.lbl_coords is not None
    window.statusbar.set_file_info("")
    assert not window.statusbar.lbl_file.isVisible()
    assert not window.statusbar._sep_file.isVisible()


def test_mode_segmented_sync_and_single_emit(window):
    bar = window.echo_toolbar
    emitted = []
    bar.mode_changed.connect(emitted.append)
    # 按钮 → combo（单次触发）
    bar._mode_segmented._buttons[2].click()
    assert bar.mode_combo.currentIndex() == 2
    assert len(emitted) == 1 and emitted[-1].value == 2
    # combo → 按钮（单次触发）
    bar.mode_combo.setCurrentIndex(1)
    assert bar._mode_segmented._buttons[1].isChecked()
    assert len(emitted) == 2 and emitted[-1].value == 1


def test_pipeline_strip_contract_variable_sync_and_compact(window, app):
    import xarray as xr

    strip = window.pipeline_strip
    emitted = []
    strip.variable_switched.connect(emitted.append)

    # 仅原始 Sv 时去噪按钮禁用
    ds_raw = xr.Dataset({
        "Sv": (("ping_time", "range_sample"), np.full((6, 8), -65.0)),
    })
    window._update_variable_list(ds_raw)
    assert not strip.btn_sv_clean.isEnabled()
    assert strip.btn_sv_raw.isChecked()

    # 写入 Sv_corrected 后自动启用，且切换发射字符串信号并与 variable_list 双向同步
    ds_clean = xr.Dataset({
        "Sv": (("ping_time", "range_sample"), np.full((6, 8), -65.0)),
        "Sv_corrected": (("ping_time", "range_sample"), np.full((6, 8), -70.0)),
    })
    window._update_variable_list(ds_clean)
    assert strip.btn_sv_clean.isEnabled()
    assert strip.btn_sv_clean.isChecked()
    assert window.variable_list.currentItem().text() == T("display_sv_corrected")

    strip.btn_sv_raw.click()
    assert emitted and emitted[-1] == "Sv"
    assert window.variable_list.currentItem().text() == T("display_sv_raw")
    strip.btn_sv_clean.click()
    assert emitted[-1] == "Sv_corrected"
    assert window.variable_list.currentItem().text() == T("display_sv_corrected")

    # 1440x860 下展示步骤摘要，1100x700 下自动进入紧凑模式（需切到工作区让流水线参与布局）
    window._show_workspace_view()
    strip.set_step("step_sv", "done", "420 pings")
    window.resize(1440, 860)
    app.processEvents()
    assert "420 pings" in strip._nodes["step_sv"].text()
    # 前序步骤传 None 保留摘要
    strip.set_step("step_sv", "done", None)
    assert "420 pings" in strip._nodes["step_sv"].text()

    window.resize(1100, 700)
    app.processEvents()
    assert "420 pings" not in strip._nodes["step_sv"].text()


def test_probe_overlay_margins_position_and_gps(window, app):
    import xarray as xr

    window._show_workspace_view()
    window.resize(1440, 860)
    app.processEvents()

    probe = window.plot_card.probe
    margins = probe.layout().contentsMargins()
    assert margins.left() >= 10
    assert margins.top() >= 6
    assert margins.bottom() >= 6
    assert probe.y() >= 30

    # 长文本更新后自动重对齐右边缘，不越界
    window._ds_Sv = xr.Dataset({
        "Sv": (("ping_time", "range_sample"), np.zeros((10, 10))),
        "echo_range": (("ping_time", "range_sample"), np.tile(np.arange(10) * 5.0, (10, 1))),
        "latitude": (("ping_time",), np.linspace(26.5, 26.6, 10)),
        "longitude": (("ping_time",), np.linspace(119.6, 119.7, 10)),
    })
    window._on_probe_moved(5, 4)
    app.processEvents()
    assert "26°" in probe.lbl_gps.text() and "119°" in probe.lbl_gps.text()
    assert "26°" in window.statusbar.lbl_gps.text()
    assert probe.x() + probe.width() + 12 <= window.echogram.legend.x()
    for label in (probe.lbl_cursor, probe.lbl_sv, probe.lbl_gps):
        assert label.isVisible()
        assert label.width() >= label.sizeHint().width()


def test_stats_filter_and_export_zarr(window, app):
    from src.gui.export_dialog import ExportDialog

    # StatsDialog 切换筛选列即时过滤
    dialog = StatsDialog()
    schools = pd.DataFrame([
        {"school_id": 1, "ping_start": 10, "ping_end": 20, "depth_start": 5.0,
         "depth_end": 10.0, "area": 100.0, "mean_sv": -50.0, "centroid_depth": 7.5},
        {"school_id": 2, "ping_start": 30, "ping_end": 40, "depth_start": 15.0,
         "depth_end": 20.0, "area": 200.0, "mean_sv": -45.0, "centroid_depth": 17.5},
    ])
    dialog.update_schools(schools)
    dialog.edit_school_filter.setText("2")
    dialog.combo_school_filter.setCurrentIndex(1)  # 仅按 ID 列过滤
    visible = [not dialog.school_table.isRowHidden(r) for r in range(2)]
    assert visible == [False, True]
    dialog.close()

    # 2.0.1 的 Zarr 导出已接通，必须保留入口。
    ed = ExportDialog(window)
    ed.show()
    app.processEvents()
    assert ed.chk_zarr.isVisible()
    ed.chk_zarr.setChecked(True)
    assert "zarr" in ed.get_formats()
    ed.close()


def test_pipeline_reopens_collapsed_task_without_losing_inputs(window, app):
    panel = window.property_panel
    school = panel._sections[panel.processing.school_group]
    panel.processing.spin_min_threshold.setValue(-48.0)
    school.set_expanded(False)
    window.dock_right.hide()
    window.pipeline_strip.step_clicked.emit("step_schools")
    app.processEvents()
    assert window.dock_right.isVisible()
    assert school.is_expanded()
    assert panel.processing.spin_min_threshold.value() == -48.0
    window.pipeline_strip.step_clicked.emit("step_integration")
    assert panel._tabs.currentIndex() == 1
    window.pipeline_strip.step_clicked.emit("step_bottom")
    assert panel._tabs.currentIndex() == 2


def test_channel_probe_and_toolbar_follow_active_data(window):
    import xarray as xr

    dims = ("channel", "ping_time", "range_sample")
    depths = np.array([[[0., np.nan, np.nan], [0., 2., 4.]],
                       [[0., np.nan, np.nan], [1., 3., 7.]]])
    sv = np.full_like(depths, -49.)
    ds = xr.Dataset({"Sv": (dims, sv), "depth": (dims, depths),
                     "echo_range": (dims, depths + 5)},
                    coords={"channel": ["A", "B"], "ping_time": [0, 1], "range_sample": [0, 1, 2]})
    window._apply_sv_to_display(ds, sv)
    assert window.plot_card.depth_ruler._max_depth == 4.
    window.property_panel.processing.combo_channel.setCurrentIndex(1)
    assert window._current_channel == "B"
    assert window.plot_card.depth_ruler._max_depth == 7.
    window._on_probe_moved(1, 2)
    assert "7.00 m" in window.plot_card.probe.lbl_cursor.text()
    window._apply_display_settings("gray", -72.25, -30.75)
    window.echo_toolbar.cmap_combo.setCurrentText("inferno")
    assert window.display_settings == {"colormap": "inferno", "vmin": -72.25, "vmax": -30.75}
    assert window.echogram._cmap_name == window.property_panel.display.combo_cmap.currentText()
    window._set_project_dirty(False)
