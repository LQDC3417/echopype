"""线段编辑、异步边界和窄栏回归。"""

import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest
import xarray as xr
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QFileDialog, QInputDialog, QMenu, QMessageBox,
)

from src.core.export import export_bottom_csv
from src.core.lines import LineManager
from src.gui.i18n import T, _TEXTS, get_language, set_language
from src.gui.main_window import MainWindow
from src.gui.property_panel import OffsetLineDialog, PropertyPanel
from src.gui.theme import LIGHT_THEME
from src.gui.toolbars import MouseMode
from src.gui.workers import guard_line_result


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ds():
    depth = np.arange(20)[None, :] * .5 + np.arange(6)[:, None] * .25
    return xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"), np.full((2, 6, 20), -60.))},
        coords={"channel": ["A", "B"], "ping_time": np.arange(6),
                "range_sample": np.arange(20), "depth": (("ping_time", "range_sample"), depth)},
    )


@pytest.fixture
def window(app, ds):
    w = MainWindow()
    w._apply_sv_to_display(ds, ds.Sv.values)
    w._current_raw_files = ["test.raw"]
    w._noise_enabled = False
    w._set_project_dirty(False)
    yield w
    w._set_project_dirty(False)
    w.close()


def assert_bottom(w, expected):
    samples = np.asarray(expected)
    np.testing.assert_allclose(w._bottom_line, samples, equal_nan=True)
    np.testing.assert_allclose(w.echogram.get_bottom_line(), samples, equal_nan=True)
    depths = samples * .5 + np.arange(6) * .25
    np.testing.assert_allclose(w.line_manager.get("bottom").values, depths, equal_nan=True)
    path = w.sed_echogram._paths["bottom"][0]
    actual = np.full(6, np.nan)
    for i in range(path.elementCount()):
        point = path.elementAt(i)
        actual[int(point.x)] = point.y
    np.testing.assert_allclose(actual, samples, equal_nan=True)


def test_update_bottom_and_both_undo_paths(window):
    w = window
    before = w.line_manager.revision
    w.echogram.set_bottom_line(np.full(6, 9.5))
    w._on_update_bottom()
    assert w.line_manager.revision > before and w._project_dirty
    assert w._ds_Sv_analysis is None and "integration" in w._stale_results
    assert_bottom(w, [9.5] * 6)
    w._select_active_line("bottom")
    w.echogram._save_line_undo()
    w._on_line_edited("bottom", np.full(6, 12.))
    for undo, redo in ((w._undo, w._redo), (w.echogram._undo_line, w.echogram._redo_line)):
        undo()
        assert_bottom(w, [9.5] * 6)
        redo()
        assert_bottom(w, [12.] * 6)


@pytest.mark.parametrize("start", [
    "_detect_bottom", "_detect_schools", "_run_integration", "_run_real_sed",
    "_redetect_local_bottom",
])
def test_stale_results_never_reach_completion(window, monkeypatch, start):
    w = window
    w._selected_ping_range = (1, 3)
    callbacks = []
    monkeypatch.setattr(w, "_start_worker", lambda worker, done: not callbacks.append(done))
    getattr(w, start)()
    w._on_line_edited("bottom", np.full(6, 11.))
    callbacks[0](object())
    assert T("line_stale") in w._message_text.toPlainText()
    assert_bottom(w, [11.] * 6)


def test_guard_compatible_with_doubles_and_channel_switch(window):
    for host in (SimpleNamespace(), SimpleNamespace(line_manager=object())):
        assert guard_line_result(host, int)("3") == 3
    done = guard_line_result(window, pytest.fail)
    window._activate_channel("B")
    done("wrong channel")
    assert T("line_stale") in window.statusbar.lbl_status.text()


def test_hidden_line_retains_undo_across_channels(window):
    w = window
    w._on_line_edited("bottom", np.full(6, 11.))
    w._select_active_line("bottom")
    w._selected_ping_range = (1, 3)
    w._edit_line_segment(erase=True)
    w.property_panel.line_list.currentItem().setCheckState(Qt.Unchecked)
    w._activate_channel("B")
    w._activate_channel("A")
    w._undo()
    assert "bottom" not in w.sed_echogram._paths
    assert "bottom" not in w.echogram.get_lines()
    w.property_panel.line_list.item(2).setCheckState(Qt.Checked)
    assert_bottom(w, [11.] * 6)
    w._redo()
    np.testing.assert_allclose(w._bottom_line, [11, np.nan, np.nan, np.nan, 11, 11])


def test_duplicate_timestamps_keep_original_ping_positions():
    lines = LineManager()
    times = [1, 1, 2]
    lines.set_line_data("bottom", [2., 3., 4.], times)
    np.testing.assert_array_equal(lines.resolve_for_pings("bottom", times), [2., 3., 4.])


def test_stroke_reversed_and_duplicate_pings(window):
    r = window.echogram
    r.set_active_line("bottom")
    r.set_bottom_line(np.full(6, 5.))
    r._enable_smoothing = False
    r._pending_stroke_undo = True
    r._bottom_draw_points = [(4., 10.), (1., 2.), (1., 4.)]
    r._apply_drawn_segment()
    assert_bottom(window, [5., 4., 6., 8., 10., 5.])
    assert len(window._undo_stack) == len(r._line_undo_stacks["bottom"]) == 1
    window._undo()
    assert_bottom(window, [5.] * 6)


def test_local_detection_uses_box_and_panel_and_undo(window, monkeypatch):
    w = window
    w._on_line_edited("bottom", np.full(6, 9.))
    w._select_active_line("surface")
    w.property_panel.processing.combo_bottom_method.setCurrentText("basic")
    calls = []

    def detect(ds, **config):
        calls.append((ds.ping_time.values.tolist(), config["method"]))
        return ds.depth.values[:, 12]

    def run(worker, done):
        worker.finished.connect(done)
        worker.run()
        return True

    monkeypatch.setattr("src.core.bottom_detection.detect_bottom", detect)
    monkeypatch.setattr(w, "_start_worker", run)
    for bounds in (None, (2, 2), (8, 9)):
        w._selected_ping_range = bounds
        w._redetect_local_bottom()
        assert w.statusbar.lbl_status.text() == T("line_select_range")
    assert not calls and not w._undo_stack
    w._current_mode = MouseMode.INSPECT
    w._on_region_selected(5, 3, 2, 0)
    assert w._selected_ping_range == (2, 4)
    w.property_panel.line_buttons["local"].click()
    assert calls == [([2, 3, 4], "basic")]
    assert_bottom(w, [9, 9, 12, 12, 12, 9])
    w._undo()
    assert_bottom(w, [9.] * 6)
    w._activate_channel("B")
    assert w._selected_ping_range is None
    w._selected_ping_range = (0, 3)
    w._reset_analysis_state()
    assert w._selected_ping_range is None


def test_live_worker_uses_corrected_slice_and_preserves_raw(window):
    from PySide6.QtTest import QTest

    w = window
    raw = w._ds_Sv.Sv.values.copy()
    w._ds_Sv["Sv_corrected"] = w._ds_Sv.Sv.copy(deep=True)
    w._ds_Sv.Sv_corrected.values[:, :, 13] = -35
    panel = w.property_panel.processing
    panel.combo_bottom_method.setCurrentText("basic")
    panel.spin_bin_skip_from_surface.setValue(0)
    panel.spin_bottom_offset.setValue(.5)
    w._on_bottom_detected(np.full(6, 10.))
    assert w.echo_toolbar.line_combo.currentData() == "bottom"
    w._selected_ping_range = (2, 4)
    w._redetect_local_bottom()
    for _ in range(200):
        if w._current_worker is None:
            break
        QTest.qWait(10)
    assert w._current_worker is None
    assert_bottom(w, [10, 10, 12, 12, 12, 10])
    np.testing.assert_array_equal(w._ds_Sv.Sv.values, raw)


def test_fill_erase_and_no_phantom_undo(window):
    w = window
    w._on_line_edited("bottom", [np.nan, 5, np.nan, 8, 9, np.nan])
    w._active_line_id = "zero"
    buttons = w.property_panel.line_buttons
    buttons["fill"].click()
    expected = [np.nan, 5, 6.5, 8, 9, np.nan]
    assert_bottom(w, expected)
    buttons["fill"].click()
    buttons["erase"].click()
    assert len(w._undo_stack) == 1
    w._selected_ping_range = (1, 3)
    buttons["erase"].click()
    np.testing.assert_allclose(w.echogram.get_bottom_line(), [np.nan] * 4 + [9, np.nan])
    buttons["fill"].click()
    buttons["erase"].click()
    assert len(w._undo_stack) == 2
    w._undo()
    assert_bottom(w, expected)


def test_offset_management_and_visibility(window, monkeypatch):
    w = window
    manager = w.line_manager
    w._on_line_edited("bottom", np.full(6, 10.))
    w._select_active_line("bottom")
    panel = w.property_panel

    def accept(dialog):
        assert dialog.base.currentData() == "bottom"
        dialog.name.setText("Near bottom")
        dialog.offset.setValue(-.5)
        return True

    monkeypatch.setattr(OffsetLineDialog, "exec", accept)
    panel.line_buttons["offset"].click()
    key = w._active_line_id
    assert manager.get(key).reference_id == "bottom"
    w._on_line_edited("bottom", np.full(6, 14.))
    np.testing.assert_allclose(manager.resolve_for_pings(key, np.arange(6)),
                               manager.get("bottom").values - .5)
    assert w.sed_echogram._paths[key][0].elementAt(0).y == 13
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Upper", True))
    panel.line_buttons["rename"].click()
    assert w.echo_toolbar.line_combo.currentText() == "Upper"
    revision = manager.revision
    monkeypatch.setattr(QColorDialog, "getColor", lambda *a: QColor("#fedcba"))
    panel.line_buttons["color"].click()
    assert manager.revision > revision and manager.get(key).color == "#fedcba"
    assert w.sed_echogram._paths[key][1].name() == "#fedcba"
    panel.line_list.currentItem().setCheckState(Qt.Unchecked)
    assert key not in w.echogram.get_lines() and key not in w.sed_echogram._paths
    assert w.echo_toolbar.line_combo.findData(key) == -1
    panel.line_list.item(3).setCheckState(Qt.Checked)
    panel.line_list.setCurrentRow(3)
    panel.line_buttons["delete"].click()
    assert key not in w.echogram.get_lines()
    for i, protected in enumerate(("zero", "surface")):
        panel.line_list.setCurrentRow(i)
        assert not panel.line_buttons["delete"].isEnabled()
        with pytest.raises(ValueError, match="protected"):
            manager.delete_line(protected)
    panel.line_buttons["new"].click()
    assert manager.get(w._active_line_id).name == "Upper"


def test_atomic_csv_and_failure_feedback(window, monkeypatch, tmp_path):
    w = window
    w._on_line_edited("bottom", [2, np.nan, 4, 5.5, 6, 7])
    path = tmp_path / "bottom.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(path), ""))
    w._export_bottom_csv()
    df = pd.read_csv(path)
    assert list(df.columns) == ["ping_idx", "ping_time", "depth_m", "sample_idx"]
    np.testing.assert_array_equal(df.ping_idx, np.arange(6))
    np.testing.assert_array_equal(df.ping_time, np.arange(6))
    np.testing.assert_allclose(df.depth_m, [1, np.nan, 2.5, 3.5, 4, 4.75])
    np.testing.assert_allclose(df.sample_idx, w._bottom_line)
    before = path.read_bytes()

    def fail(frame, target, **kwargs):
        target.write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_csv", fail)
    messages = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: messages.append(args[-1]))
    w._export_bottom_csv()
    assert "disk full" in messages[0]
    with pytest.raises(OSError):
        export_bottom_csv(w._ds_Sv, df.depth_m, path)
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]


def test_context_actions(window, monkeypatch):
    labels = []
    monkeypatch.setattr(QMenu, "exec_", lambda menu, pos: labels.extend(a.text() for a in menu.actions()))
    window.echogram.resize(600, 400)
    window.echogram._show_context_menu(QPoint(100, 100))
    assert {T("line_local"), T("line_erase"), T("line_fill"), T("line_export") + "...",
            T("line_create_offset")} <= set(labels)


@pytest.mark.parametrize("language", ["zh", "en"])
def test_narrow_lines_tab(app, language):
    assert all(set(v) == {"zh", "en"} for k, v in _TEXTS.items() if k.startswith("line_"))
    previous = get_language()
    set_language(language)
    panel = PropertyPanel()
    try:
        panel.setStyleSheet(LIGHT_THEME)
        lines = LineManager()
        lines.add_line("long", "Long name " * 15, reference_id="surface", offset_m=-.5)
        panel.set_lines(lines, "long")
        panel.resize(360, 680)
        panel.show()
        panel.show_task("lines")
        app.processEvents()
        scroll = panel._tabs.currentWidget()
        assert scroll.horizontalScrollBar().maximum() == 0
        assert all(b.width() >= b.minimumSizeHint().width() for b in panel.line_buttons.values())
        panel.processing.bottom_advanced_button.setChecked(True)
        for method in ("basic", "enhanced", "afsc"):
            panel.processing.combo_bottom_method.setCurrentText(method)
            app.processEvents()
            assert scroll.horizontalScrollBar().maximum() == 0
    finally:
        panel.close()
        set_language(previous)
