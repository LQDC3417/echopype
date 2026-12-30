"""ESU 网格叠加：列名兼容、深度转换、可见性与摘要。"""

import os

import numpy as np
import pandas as pd
import pytest
import xarray as xr

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _echo_range_ds(n_samples: int = 20) -> xr.Dataset:
    return xr.Dataset(
        {"echo_range": ("range_sample", np.arange(n_samples, dtype=np.float64))},
    )


def test_set_grid_data_column_alias_and_meta(qapp):
    from src.viz.opengl_renderer import EchogramRenderer

    r = EchogramRenderer()
    r.set_data(np.zeros((50, 20), dtype=np.float32))
    # 列名用 mean_Sv（积分真实列），depth_start/end
    df = pd.DataFrame(
        {
            "ping_start": [0, 20],
            "ping_end": [20, 40],
            "depth_start": [0.0, 5.0],
            "depth_end": [5.0, 10.0],
            "mean_Sv": [-55.0, -60.0],
            "interval": [0, 1],
            "layer": [0, 0],
        }
    )
    r.set_grid_data(df, _echo_range_ds(20), color_by="mean_Sv")
    assert r._grid_cells is not None and len(r._grid_cells) == 2
    meta = r.grid_summary()
    assert meta["color_by"] == "mean_Sv"
    assert meta["n_cells"] == 2
    assert r._overlay_visibility["grid"] is True
    # 深度 5–10 m → sample 5–10
    assert r._grid_cells[0]["sample_start"] == 0
    assert r._grid_cells[0]["sample_end"] == 5

    r.set_grid_data(None)
    assert r.grid_summary() is None
    assert r._grid_cells is None


def test_grid_visibility_and_alpha(qapp):
    from src.viz.opengl_renderer import EchogramRenderer

    r = EchogramRenderer()
    r.set_overlay_visible("grid", False)
    assert r._overlay_visibility["grid"] is False
    r.set_grid_alpha(0.5)
    assert r._grid_alpha == 0.5
    with pytest.raises(ValueError):
        r.set_overlay_visible("nope", True)


def test_surface_aligned_grid_interpolates_fractional_sample_bounds(qapp):
    from src.viz.opengl_renderer import EchogramRenderer

    renderer = EchogramRenderer()
    renderer.set_data(np.zeros((2, 4), dtype=np.float32))
    ds = xr.Dataset({"depth": ("range_sample", [1., 3., 5., 9.])})
    df = pd.DataFrame({"ping_start": [0, 0], "ping_end": [2, 2],
                       "depth_lo": [2., 7.], "depth_hi": [7., 8.], "mean_Sv": [-50., -60.]})
    renderer.set_grid_data(df, ds)
    assert [(c["sample_start"], c["sample_end"]) for c in renderer._grid_cells] == [
        (0.5, 2.5), (2.5, 2.75),
    ]


def test_grid_maps_physical_bounds_for_each_ping_in_interval(qapp):
    from src.viz.opengl_renderer import EchogramRenderer

    renderer = EchogramRenderer()
    renderer.set_data(np.zeros((3, 4), dtype=np.float32))
    ds = xr.Dataset({"depth": (("ping_time", "range_sample"),
                               [[0., 2., 4., 6.], [1., 3., 5., 7.], [1., 3., 5., 7.]])})
    df = pd.DataFrame({"ping_start": [0], "ping_end": [3],
                       "depth_lo": [2.], "depth_hi": [5.], "mean_Sv": [-50.]})
    renderer.set_grid_data(df, ds)
    renderer._offset_x = renderer._offset_y = 0.
    renderer._zoom_x = renderer._zoom_y = 2.
    assert list(renderer._grid_screen_spans(renderer._grid_cells[0])) == [
        (0., 2., 2., 5.), (2., 6., 1., 4.),
    ]


def test_new_channel_grid_and_surface_line_share_project_depth(qapp):
    from src.gui.main_window import MainWindow

    ds = xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"), np.full((2, 2, 3), -50.))},
        coords={"channel": ["A", "B"], "ping_time": [0, 1],
                "echo_range": ("range_sample", [1., 3., 5.])},
    )
    window = MainWindow()
    try:
        window._project_channel_config["surface_line"] = {"depth_m": 3.5}
        window._apply_sv_to_display(ds, ds.Sv.values)
        window._activate_channel("B")
        assert window._surface_depth_m == 3.5
        np.testing.assert_allclose(window.echogram.get_lines()["surface"], [1.25, 1.25])
    finally:
        window.close()


def test_display_panel_grid_checkbox(qapp):
    from src.gui.property_panel import DisplaySettingsPanel

    panel = DisplaySettingsPanel()
    try:
        assert panel.chk_grid_overlay.isChecked()
        assert panel.chk_grid_overlay.objectName() == "chkGridOverlay"
    finally:
        panel.close()


def test_set_grid_data_uses_2d_depth_and_handles_short_ping0(qapp):
    """R01/R02: grid overlay must use 2D physical depth and not clamp deep cells to ping 0."""
    from src.viz.opengl_renderer import EchogramRenderer

    r = EchogramRenderer()
    r.set_data(np.zeros((2, 101), dtype=np.float32))
    depth = np.full((1, 2, 101), np.nan)
    depth[0, 0, :21] = np.arange(21, dtype=float) + 2.0  # short ping 0, 2m offset
    depth[0, 1, :] = np.arange(101, dtype=float) + 2.0  # full ping 1, 2..102m
    er = depth - 2.0
    ds = xr.Dataset(
        {
            "echo_range": (("channel", "ping_time", "range_sample"), er),
            "depth": (("channel", "ping_time", "range_sample"), depth),
        },
        coords={"channel": ["A"], "ping_time": [0, 1], "range_sample": np.arange(101)},
    )
    df = pd.DataFrame(
        {
            "ping_start": [0],
            "ping_end": [2],
            "depth_start": [52.0],
            "depth_end": [57.0],
            "mean_Sv": [-50.0],
            "interval": [0],
            "layer": [0],
        }
    )
    r.set_grid_data(df, ds, color_by="mean_Sv")
    assert r._grid_cells is not None and len(r._grid_cells) == 1
    assert r._grid_cells[0]["sample_start"] == 50
    assert r._grid_cells[0]["sample_end"] == 55
