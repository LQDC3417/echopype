"""英文工作台、预设和异步底线处理回归。"""

import os
import re
from string import Formatter
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
import xarray as xr
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QGroupBox,
    QLabel,
    QListWidget,
    QMessageBox,
    QTabWidget,
    QToolBar,
)

from src.core.lines import LineManager
from src.gui import main_window, property_panel, workers
from src.gui.handlers import file_handlers
from src.gui.i18n import T, _TEXTS, get_language, set_language
from src.gui.multifreq_dialog import MultifreqDialog


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def language(request, monkeypatch, tmp_path):
    previous = get_language()
    settings = QSettings(str(tmp_path / "ui.ini"), QSettings.IniFormat)
    for module in (main_window, property_panel):
        monkeypatch.setattr(module, "QSettings", lambda *args: settings)
    monkeypatch.setattr(file_handlers, "RECENT_FILE", tmp_path / "recent.json")
    try:
        set_language(getattr(request, "param", "en"))
        yield get_language()
    finally:
        set_language(previous)


@pytest.fixture
def window(app, language):
    ds = xr.Dataset(
        {
            "Sv": (("channel", "ping_time", "range_sample"), np.full((2, 6, 20), -60.0)),
            "frequency_nominal": ("channel", [38000.0, 120000.0]),
        },
        coords={
            "channel": ["A", "B"],
            "ping_time": np.arange(6),
            "range_sample": np.arange(20),
            "depth": ("range_sample", np.arange(20) * 0.5),
        },
    )
    win = main_window.MainWindow()
    try:
        win._current_raw_files = ["航段.raw"]
        win._noise_enabled = False
        win._apply_sv_to_display(ds, ds.Sv.values)
        win.dock_left.show()
        panel = win.property_panel
        panel._sections[panel.processing.preset_group].set_expanded(True)
        win._mark_results_stale("integration", "schools", "noise", "bottom", "real_sed")
        win._refresh_workbench()
        yield win
    finally:
        win._set_project_dirty(False)
        win.close()
        app.processEvents()


def test_translations_and_placeholders_match():
    def fields(text):
        return {name for _, name, _, _ in Formatter().parse(text) if name is not None}

    for key, pair in _TEXTS.items():
        assert {"zh", "en"} <= pair.keys(), key
        zh, en = pair["zh"], pair["en"]
        assert zh and en and type(zh) is type(en), key
        if isinstance(zh, str):
            zh, en = [zh], [en]
        assert len(zh) == len(en), key
        for source, target in zip(zh, en, strict=True):
            assert source.strip() and target.strip(), key
            assert fields(source) == fields(target), key
            assert not re.search(r"[\u4e00-\u9fff]", target), key


def _menu_text(menu):
    for action in menu.actions():
        yield action.text()
        yield action.toolTip()
        if submenu := action.menu():
            yield submenu.title()
            yield from _menu_text(submenu)


def _panel_text(panel):
    for widget in panel.findChildren(QLabel) + panel.findChildren(QAbstractButton):
        yield widget.text()
        yield widget.toolTip()
    for group in panel.findChildren(QGroupBox):
        yield group.title()
    for tabs in panel.findChildren(QTabWidget):
        for index in range(tabs.count()):
            yield tabs.tabText(index)
            yield tabs.tabToolTip(index)
    for combo in panel.findChildren(QComboBox):
        yield combo.toolTip()
        for index in range(combo.count()):
            yield combo.itemText(index)
            yield combo.itemData(index, Qt.ToolTipRole) or ""
    for tree in panel.findChildren(QListWidget):
        for index in range(tree.count()):
            yield tree.item(index).text()


def test_english_workbench(window):
    win = window
    texts = [win.windowTitle(), win.statusbar.currentMessage(), *_menu_text(win.menuBar())]
    for bar in win.findChildren(QToolBar):
        texts.extend(_menu_text(bar))
        texts.extend(_panel_text(bar))
    for panel in (win.left_panel, win.property_panel, win.statusbar, win.plot_card):
        texts.extend(_panel_text(panel))
    summary = win.left_panel.survey_status.text()
    assert "Recompute: Bottom, Integration, Noise removal, SED, Schools" in summary
    assert "Channel: A" in summary and "Variable: Sv" in summary and "EDSU:" in summary
    assert "Recompute:" in win.statusbar.lbl_status.text()
    assert win.property_panel.processing.combo_channel.count() == 2
    assert win.left_panel.variable_list.count() > 0
    # 只剔除原始文件名，仍检查同一行中的系统文案。
    for text in texts:
        text = text.replace("航段.raw", "")
        assert not re.search(r"[\u4e00-\u9fff、]", text), text
        assert not re.search(r"\b(?:preset|msg|nav|menu|line|task|toolbar|result)_\w+", text), text
        assert text not in _TEXTS, text


@pytest.mark.parametrize("language", ["zh", "en"], indirect=True)
def test_builtin_presets(window, language, monkeypatch):
    processing = window.property_panel.processing
    combo = processing.combo_preset
    expected = {
        "zh": ["水库调查", "河流调查", "海洋调查", "默认配置"],
        "en": ["Reservoir Survey", "River Survey", "Ocean Survey", "Default Config"],
    }[language]
    assert [combo.itemText(i) for i in range(combo.count())] == expected
    for i, key in enumerate(("reservoir", "river", "ocean", "default")):
        assert combo.itemData(i) == key
        description = combo.itemData(i, Qt.ToolTipRole)
        assert description
        assert bool(re.search(r"[\u4e00-\u9fff]", description)) == (language == "zh")
    info = Mock()
    monkeypatch.setattr(QMessageBox, "information", info)
    processing._on_load_preset()
    assert expected[0] in info.call_args.args[2]


def test_custom_preset_fallback(app, tmp_path, monkeypatch):
    path = tmp_path / "presets.yaml"
    path.write_text(
        "presets:\n  custom:\n    name: My preset\n    description: Local settings\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(property_panel, "PRESETS_FILE", path)
    tab = property_panel.ProcessingTab()
    assert tab.combo_preset.currentText() == "My preset"
    assert tab.combo_preset.itemData(0, Qt.ToolTipRole) == "Local settings"
    tab.close()


@pytest.mark.parametrize("change", ["channel", "manager", "revision"])
def test_rejected_result_logs_expected_and_current_state(window, change, monkeypatch):
    warning = Mock()
    monkeypatch.setattr(workers.logger, "warning", warning)
    revision = window.line_manager.revision
    accept = workers.guard_line_result(window, pytest.fail)
    if change == "channel":
        window._current_channel = "B"
    elif change == "manager":
        window.line_manager = LineManager()
    else:
        window.line_manager.set_offset(LineManager.SURFACE_ID, 3.0)
    accept("unexpected callback")
    warning.assert_called_once()
    fmt, *args = warning.call_args.args
    message = fmt % tuple(args)
    assert f"expected channel='A' revision={revision}" in message
    current = window.line_manager.revision
    assert f"current channel='{window._current_channel}' revision={current}" in message
    assert T("line_stale") == window.statusbar.lbl_status.text()


@pytest.mark.parametrize("method", ["_redetect_local_bottom", "_run_integration"])
def test_failed_worker_start_hides_progress(window, method, monkeypatch):
    window._selected_ping_range = (1, 3)
    start = Mock(return_value=False)
    monkeypatch.setattr(window, "_start_worker", start)
    getattr(window, method)()
    start.assert_called_once()
    assert window.statusbar.progress.isHidden()


def test_all_nan_bottom_uses_independent_depth_array(window, monkeypatch):
    write = Mock(wraps=window.line_manager.set_line_data)
    monkeypatch.setattr(window.line_manager, "set_line_data", write)
    samples = np.full(window._ds_Sv.sizes["ping_time"], np.nan, dtype=np.float32)
    window._on_bottom_detected(samples)
    write.assert_called_once()
    line_id, depths, times = write.call_args.args
    assert line_id == LineManager.BOTTOM_ID and write.call_args.kwargs["kind"] == "detected"
    assert depths.shape == times.shape == samples.shape and depths.dtype == np.float32
    assert np.isnan(depths).all() and not np.shares_memory(depths, samples)


@pytest.mark.parametrize("language", ["zh", "en"], indirect=True)
def test_multifrequency_headers_use_hz(app, language):
    dialog = MultifreqDialog()
    for table in (dialog.summary_table, dialog.compare_table):
        headers = [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]
        assert "(Hz)" in headers[1] and all("MHz" not in label for label in headers)
    dialog.close()
