"""独立色标、标尺、探针与 Qt/OpenGL 交接的回归用例。"""

import os
from unittest.mock import Mock, call

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest
import xarray as xr
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QFont, QMouseEvent, QResizeEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.gui.i18n import T, get_language, set_language
from src.gui.plot_card import EchogramPlotCard
from src.viz import opengl_renderer as gl


@pytest.fixture
def renderer():
    app = QApplication.instance() or QApplication([])
    widget = gl.EchogramRenderer()
    widget.resize(800, 480)
    widget._layout_legend()
    widget.set_data(np.full((120, 40), -50.0))
    yield widget
    widget.close()
    app.processEvents()


def zoom(renderer):
    pt = QPointF(125, 85)
    renderer.wheelEvent(QWheelEvent(pt, pt, QPoint(), QPoint(0, 120), Qt.NoButton,
                                    Qt.NoModifier, Qt.NoScrollPhase, False))


@pytest.mark.parametrize("height", [200, 300, 640])
@pytest.mark.parametrize("pixels", [12, 15, 18])
def test_legend_bounds_spacing_and_view_independence(renderer, height, pixels):
    legend = renderer.legend
    old = renderer.size()
    renderer.resize(800, height)
    renderer.resizeEvent(QResizeEvent(renderer.size(), old))
    font = QFont(legend.font())
    font.setPixelSize(pixels)
    legend.setFont(font)
    previous = get_language()
    try:
        for language in ("zh", "en"):
            set_language(language)
            for low, high in ((-70, -20), (-120.25, -115.5), (-60.15, -60.1)):
                renderer.set_colormap("viridis", low, high)
                metrics = legend.fontMetrics()
                header, footer, ticks = legend._text_layout()
                assert legend.width() == legend.preferred_width()
                assert len(ticks) >= 2
                assert float(ticks[0][1]) == high and float(ticks[-1][1]) == low
                assert len({label for _, label in ticks}) == len(ticks)
                assert header.bottom() < ticks[0][0].top()
                assert ticks[-1][0].bottom() < footer.top()
                for rect, text in [(header, "Sv (dB)"), (footer, T("legend_no_data")), *ticks]:
                    assert legend.rect().contains(rect)
                    assert rect.width() >= metrics.horizontalAdvance(text)
                    assert rect.height() >= metrics.height()
                for (first, _), (second, _) in zip(ticks, ticks[1:]):
                    assert second.y() - first.y() >= metrics.height() + 10
                    assert first.left() >= legend.BAR_RIGHT + 9
                zoom(renderer)
                renderer.set_view_ratio(0.5, 1)
                assert legend._text_layout() == (header, footer, ticks)
    finally:
        set_language(previous)


def test_card_tracks_physical_profile_and_view(renderer):
    assert renderer._show_overlay_text
    card = EchogramPlotCard(renderer)
    assert not renderer._show_overlay_text
    card.show()
    try:
        depths = np.tile(np.arange(1., 41.), (120, 1))
        depths[0, 1:] = np.nan
        ds = xr.Dataset({"depth": (("ping_time", "range_sample"), depths)})
        renderer.set_data(np.zeros_like(depths))
        card.set_depth_coordinates(ds)
        assert card.depth_ruler._max_depth == 40
        np.testing.assert_array_equal(card.depth_ruler._profile, depths[1])
        card.probe.update_probe(1, 6., -42., "26°32.637 N  119°38.637 E")
        for width in (540, 1320, 300, 840):
            card.resize(width, 440)
            QApplication.processEvents()
            legend = renderer.legend
            assert card.ping_ruler.legend_width == legend.width()
            bar = renderer.vertical_scrollbar
            inset = 0 if bar.isHidden() else bar.width()
            assert card.ping_ruler.scrollbar_width == inset
            assert card.ping_ruler.width() - legend.width() - inset == renderer._plot_rect().width()
            pos = QPointF(12, 12)
            QApplication.sendEvent(renderer, QMouseEvent(
                QEvent.MouseMove, pos, pos, Qt.NoButton, Qt.NoButton, Qt.NoModifier
            ))
            assert card.depth_ruler.height() == renderer.height()
            assert card.ping_ruler._n_pings == 120
            assert not card.probe.geometry().intersects(legend.geometry())
            if width == 300:
                assert card.probe.isHidden()
            else:
                assert card.probe.isVisible()
                assert card.probe.geometry().right() + 12 < legend.x()
                assert renderer._plot_rect().contains(card.probe.geometry())
            zoom(renderer)
            renderer.set_view_ratio(.5, 1)
            assert card.ping_ruler._view == renderer.get_view_ratio()
            old_top = card.depth_ruler._band[0]
            for kind, y in ((QEvent.MouseButtonPress, 80), (QEvent.MouseMove, 74),
                            (QEvent.MouseButtonRelease, 74)):
                point = QPointF(60, y)
                QApplication.sendEvent(renderer, QMouseEvent(
                    kind, point, point, Qt.MiddleButton, Qt.MiddleButton, Qt.NoModifier
                ))
            top, bottom = card.depth_ruler._band
            assert top < old_top
            assert bar.value() / (bar.maximum() + bar.pageStep()) == pytest.approx(
                renderer.get_vertical_view_ratio()[0], abs=1e-6
            )
            assert top == pytest.approx(renderer._offset_y / renderer.height())
            assert bottom == pytest.approx(top + 40 * renderer._zoom_y / renderer.height())
        renderer.reset_view()
        assert card.depth_ruler._band == pytest.approx((0, 1))
    finally:
        card.close()
        renderer.setParent(None)


@pytest.mark.parametrize("fail", [False, True])
def test_texture_alignment_is_scoped(renderer, monkeypatch, fail):
    calls = Mock()
    for name in ("glPixelStorei", "glTexImage2D", "glBindTexture", "glTexParameteri"):
        monkeypatch.setattr(gl, name, getattr(calls, name))
    if fail:
        calls.glTexImage2D.side_effect = RuntimeError("upload failed")
        with pytest.raises(RuntimeError, match="upload failed"):
            renderer._upload_texture()
    else:
        renderer._upload_texture()
    assert calls.mock_calls[-3] == call.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 1)
    assert calls.mock_calls[-2][0] == "glTexImage2D"
    assert calls.mock_calls[-1] == call.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 4)


def test_paint_uses_one_painter_and_cleans_native_state(renderer, monkeypatch):
    renderer.set_grid_data(pd.DataFrame([dict(ping_start=10, ping_end=65,
        depth_start=2, depth_end=19, mean_Sv=-45.3)]))
    calls = Mock()
    for name in vars(gl):
        if name.startswith("gl") and callable(getattr(gl, name)):
            monkeypatch.setattr(gl, name, getattr(calls, name))
    factory = Mock(return_value=calls.painter)
    factory.TextAntialiasing = gl.QPainter.TextAntialiasing
    monkeypatch.setattr(gl, "QPainter", factory)
    monkeypatch.setattr(renderer, "_draw_grid_labels", calls.grid)
    monkeypatch.setattr(renderer, "_draw_overlay_text", calls.overlay)
    renderer.paintGL()
    factory.assert_called_once_with(renderer)
    assert calls.mock_calls[0] == call.painter.beginNativePainting()
    calls.assert_has_calls([
        call.glDisable(gl.GL_SCISSOR_TEST), call.glDisable(gl.GL_TEXTURE_2D),
        call.glDisable(gl.GL_LINE_STIPPLE), call.glDisable(gl.GL_LINE_SMOOTH),
        call.glBindTexture(gl.GL_TEXTURE_2D, 0), call.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 4),
        call.painter.endNativePainting(), call.painter.setClipRect(renderer._plot_rect()),
        call.painter.setRenderHint(factory.TextAntialiasing),
        call.grid(calls.painter, calls.grid.call_args.args[1]),
        call.overlay(calls.painter), call.painter.end(),
    ])
    assert calls.grid.call_args.args[1][0][2] == pytest.approx(-45.3)
    renderer.set_show_overlay_text(False)
    renderer.paintGL()
    calls.overlay.assert_called_once_with(calls.painter)

def test_vertical_scrollbar_tracks_view_without_changing_zoom(renderer):
    card = EchogramPlotCard(renderer)
    card.resize(900, 480)
    card.show()
    try:
        QApplication.processEvents()
        bar = renderer.vertical_scrollbar
        assert bar.isHidden()
        assert renderer.get_vertical_view_ratio() == pytest.approx((0, 1))
        assert renderer._plot_rect().right() + 1 == renderer.legend.x()
        changes = []
        bar.valueChanged.connect(changes.append)
        for _ in range(16):
            zoom(renderer)
        assert not changes and bar.isVisible()
        assert renderer._plot_rect().right() + 1 == bar.x()
        assert bar.geometry().right() + 1 == renderer.legend.x()
        assert bar.height() == renderer.height() and bar.y() == 0
        assert card.ping_ruler.scrollbar_width == bar.width()
        scale = renderer._zoom_x, renderer._zoom_y
        span = renderer.height() / (renderer._zoom_y * renderer._n_samples)
        assert bar.pageStep() / (bar.maximum() + bar.pageStep()) == pytest.approx(span, abs=1e-6)
        start, end = renderer.get_vertical_view_ratio()
        grip = QPoint(bar.width() // 2, round((start + end) * bar.height() / 2))
        drag = grip + QPoint(0, 32)
        QTest.mousePress(bar, Qt.LeftButton, pos=grip)
        assert bar.isSliderDown()
        QTest.mouseMove(bar, drag)
        QTest.mouseRelease(bar, Qt.LeftButton, pos=drag)
        assert changes and renderer.get_vertical_view_ratio()[0] > start
        assert card.depth_ruler._band[0] == pytest.approx(-renderer.get_vertical_view_ratio()[0] / span)
        assert (renderer._zoom_x, renderer._zoom_y) == scale
        changes.clear()
        for value in (0, bar.maximum() // 2, bar.maximum()):
            bar.setValue(value)
            start = value / bar.maximum() * (1 - span)
            assert renderer.get_vertical_view_ratio() == pytest.approx((start, start + span))
            assert card.depth_ruler._band == pytest.approx((-start / span, (1-start) / span))
            assert (renderer._zoom_x, renderer._zoom_y) == scale
        assert changes == [0, bar.maximum() // 2, bar.maximum()]
        renderer.set_vertical_view_ratio(-1, 0)
        assert bar.value() == 0
        renderer.set_vertical_view_ratio(1, 2)
        assert bar.value() == bar.maximum()
        assert len(changes) == 3
        card.resize(680, 350)
        QApplication.processEvents()
        assert renderer.get_vertical_view_ratio() == pytest.approx((1-span, 1))
        assert bar.geometry().right() + 1 == renderer.legend.x()
        assert bar.height() == renderer.height()
        renderer.reset_view()
        assert bar.isHidden() and not card.ping_ruler.scrollbar_width
        assert renderer._plot_rect().right() + 1 == renderer.legend.x()
        assert not bar.maximum() and len(changes) == 3
        zoom(renderer)
        assert bar.isVisible()
        pt = QPointF(125, 85)
        renderer.wheelEvent(QWheelEvent(pt, pt, QPoint(), QPoint(0, -120), Qt.NoButton,
                                        Qt.NoModifier, Qt.NoScrollPhase, False))
        assert bar.isHidden() and not card.ping_ruler.scrollbar_width
        assert renderer.get_vertical_view_ratio() == pytest.approx((0, 1))
        assert renderer.get_view_ratio() == pytest.approx((0, 1))
        assert len(changes) == 3
    finally:
        card.close()
        renderer.setParent(None)


def test_downsample_before_lut_and_mask_cache(renderer, monkeypatch):
    from matplotlib import colormaps

    calls = Mock()
    for name in vars(gl):
        if name.startswith("gl") and callable(getattr(gl, name)):
            monkeypatch.setattr(gl, name, getattr(calls, name))
    calls.glGenTextures.side_effect = [41, 42]
    factory = Mock(return_value=calls.painter)
    monkeypatch.setattr(gl, "QPainter", factory)
    indexer = Mock(wraps=gl.color_indices)
    monkeypatch.setattr(gl, "color_indices", indexer)
    data = np.linspace(-100, 0, 120, dtype=np.float32).reshape(10, 12)
    data[0, ::3] = [np.nan, np.inf, -np.inf, -45]
    renderer.set_data(data)
    renderer.set_colormap("viridis", -70, -20)
    renderer._max_tex_size = 4
    mask = np.ones_like(data, dtype=bool)
    mask[0, 0] = False
    renderer.set_noise_mask(mask)
    renderer.set_school_mask(mask)
    renderer.paintGL()
    sampled = data[::3, ::3]
    np.testing.assert_equal(indexer.call_args.args[0], sampled)
    rgba, noise, school = [c.args[-1] for c in calls.glTexImage2D.call_args_list]
    expected = colormaps["viridis"](np.clip((sampled.T + 70) / 50, 0, 1), bytes=True)
    expected[~np.isfinite(sampled.T)] = (112, 119, 128, 255)
    np.testing.assert_equal(rgba, expected)
    assert rgba.dtype == np.uint8 and rgba.flags.c_contiguous
    assert school.shape == noise.shape == rgba.shape
    assert noise[0, 0, 3] == school[0, 0, 3] == 0
    assert school[1, 1, 3] < school[0, 1, 3]
    assert calls.glPixelStorei.call_args_list == [
        call(gl.GL_UNPACK_ALIGNMENT, 1), call(gl.GL_UNPACK_ALIGNMENT, 4)
    ] * 3 + [call(gl.GL_UNPACK_ALIGNMENT, 4)]
    renderer.paintGL()
    assert calls.glTexImage2D.call_count == 3
    assert calls.glBegin.call_args_list.count(call(gl.GL_QUADS)) == 6
    renderer.set_school_mask(~mask)
    renderer.paintGL()
    assert calls.glGenTextures.call_count == 2 and calls.glTexImage2D.call_count == 4
    renderer.set_noise_mask(None)
    renderer.set_school_mask(None)
    renderer.paintGL()
    assert calls.glDeleteTextures.call_args_list == [call([41]), call([42])]
    assert not renderer._noise_tex and not renderer._school_tex
