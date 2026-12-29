"""独立 TS 声图、双向视口和项目切换的回归测试。"""

import os
from unittest.mock import Mock, call

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest
import xarray as xr
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QSplitter

from src.core.ep_project import EpProject
from src.gui.i18n import T, _TEXTS
from src.gui.main_window import MainWindow
from src.gui.sed_stats_dialog import SedStatsDialog
from src.viz import opengl_renderer as gl
from src.viz.sed_echogram import SedEchogramRenderer


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def targets():
    return pd.DataFrame({
        "ping_idx": [0, 195, 196], "sample_idx": [0, 97, 97],
        "depth_m": [0., 19.4, 19.5], "ts_db": [-78., -42., -18.],
        "ts_uncompensated_db": [-85., -49., -28.],
        "alongship_deg": [1., 2., np.nan], "athwartship_deg": [1., 2., -1.5],
        "norm_pulse": [np.nan, 1., 1.25],
    }, index=[30, 20, 10])


@pytest.fixture
def renderer(app):
    r = SedEchogramRenderer()
    r.resize(900, 400)
    r.show()
    r.set_data_shape(200, 100)
    yield r
    r.close()


@pytest.fixture
def dataset():
    depth = np.arange(100)[None, :] * .2 + np.arange(200)[:, None] * .01
    return xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"), np.full((2, 200, 100), -60.))},
        coords={"channel": ["A", "B"], "ping_time": np.arange(200),
                "range_sample": np.arange(100), "depth": (("ping_time", "range_sample"), depth)},
    )


@pytest.fixture
def window(app, monkeypatch):
    w = MainWindow()
    monkeypatch.setattr(w, "_show_stats", lambda: None)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    yield w
    w._set_project_dirty(False)
    w.close()


def test_legend_and_view_state(renderer, targets):
    r = renderer
    for frame in (pd.DataFrame(), targets):
        r.set_single_targets(frame)
        assert r.get_data() is frame
        assert not r.grab().isNull()
    assert r.legend.unit_label == "TS (dB)"
    assert (r._vmin, r._vmax, r._cmap_name) == (-70., -20., "viridis")
    r.set_colormap("inferno", -102.5, -15.)
    legend = r.legend
    assert legend.width() == legend.preferred_width()
    header, footer, ticks = legend._text_layout()
    assert ticks[0][1] == "-15.0" and ticks[-1][1] == "-102.5"
    boxes = [header, *(rect for rect, _ in ticks), footer]
    assert all(legend.rect().contains(box) for box in boxes)
    assert all(a.bottom() < b.top() for a, b in zip(boxes, boxes[1:]))
    assert all(legend.fontMetrics().horizontalAdvance(v) <= box.width() for box, v in ticks)
    assert r.vertical_scrollbar.isHidden()
    state = (.2, .7, .1, .4)
    changes = []
    r.zoom_changed.connect(lambda *args: changes.append(args))
    r.set_view_state(*state)
    r.set_view_state(*state)
    assert len(changes) == 1
    assert r.get_view_state() == pytest.approx(state)
    assert r.vertical_scrollbar.isVisible()
    assert r._plot_rect().right() + 1 == r.vertical_scrollbar.x()
    r.resize(700, 350)
    assert r.get_view_state() == pytest.approx(state)
    r.reset_view()
    assert r.vertical_scrollbar.isHidden()


def test_nearest_target_probe_and_edges(renderer, targets, dataset):
    r = renderer
    r.set_depth_coordinates(dataset.depth)
    r.set_single_targets(targets)
    assert r.probe.testAttribute(Qt.WA_TransparentForMouseEvents)
    pos = QPointF(*r._data_to_screen(196, 97))
    r._update_hover(pos)
    assert r._hit == 2
    assert r.probe.isVisible()
    assert r.probe.geometry().right() < pos.x()
    assert r.probe.geometry().bottom() < pos.y()
    assert r._plot_rect().contains(r.probe.geometry())
    assert [v.text() for v in r.probe.values] == [
        "#196", "19.50 m", "-18.0 dB", "-- / -1.50°", "1.25",
    ]
    r._update_hover(QPointF(*r._data_to_screen(20, 15)))
    assert r._hit is None
    assert [v.text() for v in r.probe.values][:3] == ["#20", "3.20 m", "--"]
    r.leaveEvent(QEvent(QEvent.Leave))
    assert r.probe.isHidden()
    r.set_data_shape(0, 0)
    r._update_hover(pos)
    assert r.probe.isHidden()


def test_split_and_empty_detection(window, dataset, targets):
    w = window
    splitter = w.echogram_splitter
    assert isinstance(splitter, QSplitter)
    assert [splitter.widget(i) for i in range(2)] == [w.plot_card, w.sed_plot_card]
    assert w.sed_plot_card.isHidden() and not w._act_sed.isChecked()
    w._act_sed.trigger()
    assert not w.sed_plot_card.isHidden()
    w.sed_plot_card.close_button.click()
    assert not w._act_sed.isChecked()
    w._apply_sv_to_display(dataset, dataset.Sv.values)
    w._on_real_sed_done((targets, None))
    assert w._act_sed.isChecked() and not w.sed_plot_card.isHidden()
    assert w.sed_echogram.get_data() is targets
    assert w.sed_plot_card.count_badge.text() == T("sed_count", n=3)
    assert splitter.orientation() == Qt.Vertical
    w._act_horizontal.trigger()
    assert splitter.orientation() == Qt.Horizontal
    w._act_vertical.trigger()
    assert splitter.orientation() == Qt.Vertical
    w._on_real_sed_done((pd.DataFrame(), None))
    assert w.echogram._single_targets is None
    assert not w.sed_echogram._ping.size
    assert w.sed_plot_card.count_badge.text() == T("sed_count", n=0)


def test_linked_view_and_cursor(window, dataset):
    w = window
    w._apply_sv_to_display(dataset, dataset.Sv.values)
    sv, ts = w.echogram, w.sed_echogram
    sv.set_view_state(.1, .8, .2, .9)
    w._act_sed.trigger()
    assert ts.get_view_state() == pytest.approx(sv.get_view_state())
    assert not ts.vertical_scrollbar.isHidden()
    ts.set_colormap("inferno", -102.5, -12.5)
    assert ts.legend.width() == sv.legend.width()
    assert ts.get_view_state() == pytest.approx(sv.get_view_state())
    assert sv._cmap_name != "inferno"
    np.testing.assert_equal(w.sed_plot_card.depth_ruler._profile, w.plot_card.depth_ruler._profile)
    events = []
    for source, peer in ((sv, ts), (ts, sv)):
        source.zoom_changed.connect(lambda *args: events.append(args))
        state = (.25, .75, .3, .6) if source is sv else (.05, .5, .2, .8)
        events.clear()
        source.set_view_state(*state)
        assert 1 <= len(events) <= 2
        assert peer.get_view_state() == pytest.approx(state)
        bar = source.vertical_scrollbar
        bar.setValue(bar.maximum())
        assert peer.get_vertical_view_ratio()[1] == pytest.approx(1.)
        point = QPointF(source._plot_rect().center())
        source.wheelEvent(QWheelEvent(point, point, QPoint(), QPoint(0, 120),
                                      Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
        assert peer.get_view_state() == pytest.approx(source.get_view_state())
        source._update_hover(point)
        assert peer._linked_crosshair == pytest.approx(source._screen_to_data(point.x(), point.y()))
        source.eventFilter(source.legend, QEvent(QEvent.Enter))
        assert peer._linked_crosshair is None
        source._update_hover(point)
        source.leaveEvent(QEvent(QEvent.Leave))
        assert peer._linked_crosshair is None
    w.nav_bar.view_moved.emit(.3, .9)
    assert ts.get_view_state() == pytest.approx(sv.get_view_state())
    before = sv.get_view_state()
    for kind, dx in ((QEvent.MouseButtonPress, 0), (QEvent.MouseMove, 10),
                     (QEvent.MouseButtonRelease, 10)):
        pos = point + QPointF(dx, dx)
        QApplication.sendEvent(ts, QMouseEvent(kind, pos, pos, Qt.MiddleButton,
                                               Qt.MiddleButton, Qt.NoModifier))
    assert sv.get_view_state() != before
    assert sv.get_view_state() == pytest.approx(ts.get_view_state())
    w._fit_view()
    assert ts.get_view_state() == pytest.approx((0., 1., 0., 1.))
    w.sed_plot_card.close_button.click()
    sv._update_hover(QPointF(5, 5))
    assert ts._linked_crosshair is None


def test_channel_project_and_lines(window, dataset, targets, tmp_path):
    w = window
    w._apply_sv_to_display(dataset, dataset.Sv.values)
    w._on_real_sed_done((targets, None))
    sv, ts = w.echogram, w.sed_echogram
    sv.set_lines({"bottom": np.full(200, 85.), "surface": np.full(200, 15.),
                  "other": np.full(200, 34.)})
    assert set(ts._paths) == {"bottom", "surface", "other"}
    sv.set_overlay_visible("bottom", False)
    assert "bottom" not in ts._paths
    sv.set_overlay_visible("bottom", True)
    sv.set_active_line("bottom")
    sv._save_line_undo()
    sv._set_active_line_values(np.full(200, 80.))
    assert ts._paths["bottom"][0].elementAt(0).y == 80.
    assert sv._undo_line(line_id="bottom", _notify=False)
    assert ts._paths["bottom"][0].elementAt(0).y == 85.
    assert sv._redo_line(line_id="bottom", _notify=False)
    assert ts._paths["bottom"][0].elementAt(0).y == 80.
    w._activate_channel("B")
    assert not ts._ping.size and "other" not in ts._paths
    w._activate_channel("A")
    assert len(ts._ping) == len(sv._single_targets) == 3
    project = EpProject()
    project.sed_df = targets
    w._copy_gui_state_to_project(project)
    path = tmp_path / "sed.ep"
    project.save(path)
    w._reset_analysis_state()
    assert ts.get_data() is None and w.sed_plot_card.isHidden()
    w._on_project_loaded(dataset, EpProject.load(path), path)
    assert not w.sed_plot_card.isHidden()
    assert len(ts._ping) == len(sv._single_targets) == 3
    w._on_project_loaded(dataset, EpProject())
    assert not ts._ping.size and sv._single_targets is None


def test_gl_crosshair_uses_existing_painter(app, monkeypatch):
    r = gl.EchogramRenderer()
    r.set_data(np.ones((20, 10)))
    r.set_linked_crosshair(2, 3)
    calls = Mock()
    for name in ("glDisable", "glBindTexture", "glPixelStorei", "glClear"):
        monkeypatch.setattr(gl, name, getattr(calls, name))
    monkeypatch.setattr(r, "_draw_native_scene", lambda: [])
    r.set_show_overlay_text(False)
    factory = Mock(return_value=calls.painter)
    monkeypatch.setattr(gl, "QPainter", factory)
    r.paintGL()
    factory.assert_called_once_with(r)
    order = calls.mock_calls
    assert (order.index(call.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 4))
            < order.index(call.painter.endNativePainting())
            < order.index(call.painter.setClipRect(r._plot_rect()))
            < next(i for i, c in enumerate(order) if c[0] == "painter.drawLine")
            < order.index(call.painter.end()))
    r.close()


def test_sed_translations():
    keys = """sed_view sed_vertical sed_horizontal sed_title sed_close sed_count sed_ts
              sed_legend_title sed_legend_hint sed_angles sed_norm scale_dialog scale_min
              sed_box sed_box_hint sed_stats sed_empty sed_mean sed_median sed_min sed_max
              sed_depth_hist sed_ts_hist sed_frequency sed_stats_close
              scale_max scale_error scale_apply scale_ok scale_cancel""".split()
    for key in keys:
        assert all(_TEXTS[key][lang] for lang in ("zh", "en"))


def test_pulse_geometry_hit_and_cache(renderer):
    r = renderer
    frame = pd.DataFrame({
        "ping_idx": [50, 51, 100], "sample_idx": [24, 39, 50],
        "sample_start": [20, np.nan, np.nan], "sample_end": [40, 43, np.nan],
        "pulse_len": [21, 5, np.nan], "ts_db": [-30, -40, -50],
    })
    r.set_single_targets(frame)
    r.grab()
    np.testing.assert_equal(r._start, [20, 37, 50])
    np.testing.assert_equal(r._end, [40, 41, 50])
    assert r._pulse_rect(0).height() == pytest.approx(21 * r._zoom_y)
    # 峰线穿过实际峰值，不随不对称脉冲的几何中心移动。
    x, peak = r._data_to_screen(50, 24)
    dpr = r.devicePixelRatioF()
    image = r._pulse_layer
    fill = image.pixelColor(round(x * dpr), round((peak + 12) * dpr))
    assert fill == r._colors[0].color()
    assert image.pixelColor(round(x * dpr), round(peak * dpr)) != fill
    # 靠近第一条脉冲末端，虽离第二条的中心更近，仍优先命中第一条。
    r._update_hover(QPointF(*r._data_to_screen(50, 39)))
    assert r._hit == 0
    layer = r._pulse_layer
    r.grab()
    assert r._pulse_layer is layer
    r.set_colormap("inferno", -80, -10)
    r.grab()
    assert r._pulse_layer is not layer
    r.set_data_shape(2000, 30000)
    r.set_single_targets(frame.rename(columns={"ping_idx": "ping_idx_center",
                                               "sample_idx": "depth_idx_center"}))
    r.grab()
    assert r._pulse_rect(2).width() == r._pulse_rect(2).height() == 3


def _left_drag(r, start, end, mods=Qt.NoModifier):
    for kind, pos in ((QEvent.MouseButtonPress, start), (QEvent.MouseMove, end),
                      (QEvent.MouseButtonRelease, end)):
        buttons = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
        QApplication.sendEvent(r, QMouseEvent(kind, pos, pos, Qt.LeftButton, buttons, mods))


def test_pan_and_both_box_gestures(renderer):
    r = renderer
    r.set_depth_coordinates(np.arange(100) * .2)
    r.set_single_targets(pd.DataFrame({
        "ping_idx": [55], "sample_idx": [32], "ts_db": [-50.],
        "sample_start": [25], "sample_end": [45],
    }, index=[92]))
    selections = []
    r.targets_selected.connect(lambda frame, box: selections.append((frame, box)))
    r.set_view_state(.1, .8, .2, .7)
    before = r.get_view_state()
    _left_drag(r, QPointF(100, 80), QPointF(120, 94))
    assert r.get_view_state() != before and not selections
    a = QPointF(*r._data_to_screen(53, 42))
    b = QPointF(*r._data_to_screen(59, 47))
    _left_drag(r, b, a, Qt.ShiftModifier)
    r.set_box_mode(True)
    _left_drag(r, a, b)
    _left_drag(r, a, a + QPointF(2, 2))
    assert len(selections) == 2
    for frame, box in selections:
        assert list(frame.index) == [92] and frame.iloc[0].depth_m == pytest.approx(6.4)
        assert box == pytest.approx(dict(ping_start=53, ping_end=59, depth_min=8.4, depth_max=9.4))


def test_box_stats_linear_domain_and_empty(window, dataset):
    frame = pd.DataFrame({"ts_db": [-40., -60.], "depth_m": [2., 4.],
                          "sample_idx": [10, 20], "ping_idx": [10, 30]})
    window._apply_sv_to_display(dataset, dataset.Sv.values)
    window._on_real_sed_done((frame, None))
    window.sed_plot_card.box_button.click()
    r = window.sed_echogram
    assert r._box_mode
    _left_drag(r, QPointF(0, 0), QPointF(*r._data_to_screen(80, 50)))
    dlg = window.findChild(SedStatsDialog)
    assert dlg.isVisible()
    assert dlg.stats == pytest.approx(dict(sed_mean=-42.967086, sed_median=-50.,
                                           sed_min=-60., sed_max=-40.))
    assert dlg.depth_hist.counts.tolist() == dlg.ts_hist.counts.tolist() == [1, 1]
    assert not dlg.grab().isNull()
    dlg.close()
    empty = SedStatsDialog(frame.iloc[:0], dict(ping_start=0, ping_end=1,
                                               depth_min=np.nan, depth_max=np.nan))
    assert T("sed_empty") in [label.text() for label in empty.findChildren(QLabel)]
    empty.close()


def test_numpy_hover_cache_and_clear(window, dataset, monkeypatch):
    ds = dataset.assign_coords(latitude=("ping_time", np.full(200, 26.)),
                               longitude=("ping_time", np.full(200, 117.)))
    window._apply_sv_to_display(ds, ds.Sv.values)
    ts = window.sed_echogram
    assert np.shares_memory(ts._depth, window._cursor_coords.depth)
    with monkeypatch.context() as m:
        m.setattr(xr.DataArray, "isel", Mock(side_effect=AssertionError("unexpected isel")))
        window._on_probe_moved(10, 20)
        assert ts._depth_at(10, 20) == pytest.approx(4.1)
        assert "4.10 m" in window.plot_card.probe.lbl_depth.text()
        assert "117" in window.statusbar.lbl_gps.text()
    window._ds_Sv = dataset.drop_vars("depth")
    window._on_probe_moved(10, 20)
    assert window.statusbar.lbl_gps.text() == T("status_gps")
    assert window.statusbar.lbl_depth.text() == T("status_depth")
    window._reset_analysis_state()
    assert window._cursor_coords is None and ts._depth is None


def test_source_pulse_maps_to_merged_grid_without_mutating_records(window):
    from src.core.merge import merge_aligned

    def part(day, step):
        return xr.Dataset({"Sv": (("ping_time", "range_sample"), np.full((1, 10), -60.))},
                          coords={"ping_time": [np.datetime64(day, "ns")],
                                  "echo_range": ("range_sample", np.arange(10) * step)})

    ds = merge_aligned([part("2026-02-02", 3.), part("2026-02-01", 1.)])
    window._apply_sv_to_display(ds, ds.Sv.values)
    frame = pd.DataFrame([dict(ping_idx=1, sample_idx=4, sample_start=3, sample_end=5,
                               range_m=12., depth_m=12., ts_db=-40.)])
    original = frame.copy()
    window.echogram.set_single_targets(frame)
    ts = window.sed_echogram
    assert ts._sample[0] == window.echogram._single_targets[0, 1] == 12
    assert ts._end[0] - ts._start[0] + 1 == 9
    pd.testing.assert_frame_equal(frame, original)


def test_minimum_bars_draw_color_and_empty_box(renderer):
    r = renderer
    r.set_data_shape(2000, 30000)
    r.set_single_targets(pd.DataFrame([dict(ping_idx=500, sample_idx=15000, ts_db=-42.)]))
    r.grab()
    dpr = r.devicePixelRatioF()
    x, y = r._data_to_screen(500, 15000)
    color = r._pulse_layer.pixelColor(int(x * dpr), int(y * dpr))
    assert color == r._colors[0].color()
    assert r._hit_at(QPointF(x + 6, y)) == 0
    assert r._hit_at(QPointF(x + 10, y)) is None
    selected = []
    r.targets_selected.connect(lambda frame, box: selected.append(frame))
    _left_drag(r, QPointF(10, 10), QPointF(45, 45), Qt.ShiftModifier)
    assert len(selected) == 1 and selected[0].empty


def test_sparse_transposed_depth_and_bad_gps(renderer):
    from src.viz.cursor_coordinates import CursorCoordinates

    ds = xr.Dataset({
        "depth": ("ping_time", [10., 20.]),
        "echo_range": (("range_sample", "ping_time"), [[1., 2.], [4., 5.]]),
        "latitude": ("ping_time", [20., 30.]),
        "longitude": ("time", [110., 120.]),
    }).chunk({"ping_time": 1})
    cache = CursorCoordinates(ds)
    renderer.set_depth_coordinates(cache.depth)
    assert renderer._depth_at(1, 0) == 2.
    assert np.isnan(renderer._depth_at(3, 0))
    assert cache.gps(0) == (None, None)
