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
from PySide6.QtWidgets import QApplication, QMessageBox, QSplitter

from src.core.ep_project import EpProject
from src.gui.i18n import T, _TEXTS
from src.gui.main_window import MainWindow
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
              scale_max scale_error scale_apply scale_ok scale_cancel""".split()
    for key in keys:
        assert all(_TEXTS[key][lang] for lang in ("zh", "en"))
