"""方案 A 的颜色兼容、绘制顺序、显示偏好与窄侧栏回归。"""

import os
from unittest.mock import Mock, call

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import QRect, QSettings
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication

from src.core.ep_project import EpProject
from src.core.lines import LineManager
from src.gui import main_window, property_panel
from src.gui.i18n import _TEXTS, get_language, set_language
from src.gui.theme import LIGHT_THEME
from src.viz import opengl_renderer as gl
from src.viz.sed_echogram import SedEchogramRenderer


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("surface, bottom, expected", [
    ("#4Ec9B0", "#FFCC00", ("#22D3EE", "#E11D48")),
    ("#00ff88", "#123456", ("#00ff88", "#123456")),
    ("#ffcc00", "#4ec9b0", ("#ffcc00", "#4ec9b0")),
])
def test_line_defaults_and_ep_migration(tmp_path, surface, bottom, expected):
    project = EpProject()
    lines = project.line_manager
    lines.set_line_data("bottom", [4., 5.])
    assert (lines.get("surface").color, lines.get("bottom").color) == ("#22D3EE", "#E11D48")
    lines.get("surface").color = surface
    lines.get("bottom").color = bottom
    lines.add_line("other", "Other", reference_id="zero", color="#ffcc00")
    path = project.save(tmp_path / "colors.ep")
    for loaded in (EpProject.load(path).line_manager,
                   LineManager.from_records(lines.to_records()[1:])):
        assert (loaded.get("surface").color, loaded.get("bottom").color) == expected
        assert loaded.get("other").color == "#ffcc00"


def test_mask_palette_and_texture_cache(app, monkeypatch):
    sv = gl.EchogramRenderer()
    mask = np.zeros((6, 5), bool)
    mask[1:5, 1:4] = True
    mask[1, 1] = False
    school = sv._mask_rgba(mask, school=True)
    assert tuple(school[2, 2]) == (255, 158, 26, 36)  # 对角缺口不影响四邻域
    assert tuple(school[2, 1]) == (255, 199, 51, 242)
    assert tuple(school[1, 1]) == (0, 0, 0, 0)
    assert tuple(sv._mask_rgba(mask)[2, 4]) == (100, 116, 139, 108)
    monkeypatch.setattr(gl, "glGenTextures", Mock(side_effect=[11, 12]))
    monkeypatch.setattr(sv, "_upload_rgba", Mock())
    monkeypatch.setattr(sv, "_draw_texture", Mock())
    sv.set_noise_mask(mask)
    sv.set_school_mask(mask)
    for _ in range(2):
        sv._draw_noise_overlay()
        sv._draw_school_overlay()
    assert sv._upload_rgba.call_count == 2
    assert sv._draw_texture.call_args_list == [call(11), call(12)] * 2
    sv.close()


def test_shared_strokes_and_limits(app, monkeypatch):
    sv, ts = gl.EchogramRenderer(), SedEchogramRenderer()
    lines = {"bottom": [12, 13], "surface": [2, 2]}
    sv.set_lines(lines)
    ts.set_lines(lines, {})
    draw = Mock()
    monkeypatch.setattr(sv, "_draw_named_line", draw)
    sv._draw_named_lines()
    for entry, (key, color, width, extra) in zip(draw.call_args_list, [
        ("bottom", "#E11D48", 2.4, 1.8), ("surface", "#22D3EE", 1.8, 1.4)
    ], strict=True):
        assert QColor.fromRgbF(*entry.args[1]) == ts._paths[key][1] == QColor(color)
        assert entry.kwargs["dashed"] == (key == "surface")
        for view in (sv, ts):
            halo, main = view._line_strokes(entry.args[1], key == "surface")
            assert main[1] == width and halo[1] == pytest.approx(width + extra)
    for view in (sv, ts):
        view.set_line_widths(8, -.1)
        assert (view._bottom_line_width, view._surface_line_width) == (4., 1.)
        view.close()
    sv.set_grid_alpha(1.5)
    assert sv._grid_alpha == .60
    sv.set_grid_alpha(-1.)
    assert sv._grid_alpha == 0.


def test_grid_pills_target_forwarding_and_native_cleanup(app, monkeypatch):
    sv = gl.EchogramRenderer()
    sv.resize(800, 400)
    sv.set_data(np.full((40, 20), -50.))
    sv.set_grid_data(pd.DataFrame([dict(ping_start=1, ping_end=30, depth_start=1,
                                       depth_end=15, mean_Sv=-45.3)]))
    sv.set_show_overlay_text(False)
    sv.set_linked_crosshair(2, 3)
    events = Mock()
    for name, func in vars(gl).items():
        if name.startswith("gl") and callable(func):
            monkeypatch.setattr(gl, name, getattr(events, name))
    targets = pd.DataFrame(dict(ping_idx=[4, 8], sample_idx=[2, 3]))
    received = []
    sv.targets_changed.connect(received.append)
    sv.set_single_targets(targets)
    assert len(received) == 1 and received[0] is targets
    events.glDrawArrays.assert_not_called()
    factory = Mock(return_value=events.painter)
    factory.TextAntialiasing = QPainter.TextAntialiasing
    factory.Antialiasing = QPainter.Antialiasing
    events.painter.fontMetrics.return_value.boundingRect.return_value = QRect(0, 0, 32, 14)
    monkeypatch.setattr(gl, "QPainter", factory)
    sv.paintGL()
    factory.assert_called_once_with(sv)
    calls = events.mock_calls
    names = [c[0] for c in calls]
    assert (calls.index(call.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 4))
            < names.index("painter.endNativePainting") < names.index("painter.drawRoundedRect")
            < names.index("painter.drawText") < names.index("painter.drawLine")
            < names.index("painter.end"))
    events.painter.setBrush.assert_called_once_with(QColor(255, 255, 255, 224))
    assert events.painter.drawText.call_args.args[-1] == "-45.3"
    sv.set_grid_labels_visible(False)
    sv.paintGL()
    events.glDrawArrays.assert_not_called()
    assert events.painter.drawRoundedRect.call_count == 1
    assert events.painter.drawText.call_count == 1
    sv.close()


def test_live_style_reset_and_isolated_restore(app, monkeypatch, tmp_path):
    path = str(tmp_path / "style.ini")

    def isolated_settings(*args):
        return QSettings(path, QSettings.IniFormat)

    for module in (main_window, property_panel):
        monkeypatch.setattr(module, "QSettings", isolated_settings)
    monkeypatch.setattr(QApplication, "applicationName", lambda: "Echogram")

    def check(window, alpha, labels, bottom, surface):
        assert window.echogram._grid_alpha == alpha
        assert window.echogram._show_grid_labels is labels
        for view in (window.echogram, window.sed_echogram):
            assert (view._bottom_line_width, view._surface_line_width) == (bottom, surface)

    first = main_window.MainWindow()
    try:
        display = first.property_panel.display
        check(first, .16, True, 2.4, 1.8)
        display.grid_alpha.setValue(43)
        assert display.lbl_grid_alpha.text() == "43%"
        display.chk_grid_labels.click()
        display.spin_bottom_width.setValue(3.2)
        display.spin_surface_width.setValue(2.6)
        check(first, .43, False, 3.2, 2.6)
    finally:
        first.close()

    second = main_window.MainWindow()
    try:
        check(second, .43, False, 3.2, 2.6)
        display = second.property_panel.display
        display.set_values("jet", -85., -35.)
        display.chk_grid_overlay.setChecked(False)
        display.btn_reset_display.click()
        check(second, .16, True, 2.4, 1.8)
        assert not display.chk_grid_overlay.isChecked()
        assert display.combo_cmap.currentText() == "jet"
        assert (display.spin_vmin.value(), display.spin_vmax.value()) == (-85., -35.)
    finally:
        second.close()
    assert isolated_settings().value("display/gridAlpha", type=float) == .16


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_display_translations_and_sidebar(app, lang):
    keys = ("grid_opacity", "grid_percent", "show_grid_labels", "bottom_width", "surface_width",
            "width_unit", "reset_display", "reset_display_hint")
    assert all(_TEXTS[key][lang] for key in keys)
    previous = get_language()
    set_language(lang)
    panel = property_panel.PropertyPanel()
    try:
        panel.setStyleSheet(LIGHT_THEME)
        panel.resize(360, 680)
        panel.show_task("display")
        panel.show()
        app.processEvents()
        assert panel.display.btn_reset_display.isVisible()
        assert panel._tabs.currentWidget().horizontalScrollBar().maximum() == 0
    finally:
        panel.close()
        set_language(previous)
