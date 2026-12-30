"""手动噪声框、自动去噪策略、同网格视野与 .ep 1.3 历史回归。"""

import os
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import h5py
import numpy as np
import pytest
import xarray as xr
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from src.core.ep_project import EpProject
from src.core.processing import apply_manual_mask
from src.gui.handlers import processing_handlers
from src.gui.i18n import T
from src.gui.main_window import MainWindow
from src.gui.workers import NoiseRemovalWorker
from src.viz.opengl_renderer import EchogramRenderer


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def dataset():
    values = np.full((2, 8, 6), -60.0)
    values[0, 1, 1] = -40
    values[0, 6:, 4:] = np.nan
    return xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"), values)},
        coords={
            "channel": ["A", "B"], "ping_time": np.arange(8),
            "range_sample": np.arange(6), "echo_range": ("range_sample", np.arange(6.)),
        },
    )


@pytest.fixture
def window(app, dataset, monkeypatch, tmp_path):
    w = MainWindow()
    monkeypatch.setattr(w, "_start_worker", Mock(side_effect=AssertionError("意外启动后台任务")))
    w._current_raw_files = [tmp_path / "demo.raw"]
    w._apply_sv_to_display(dataset, dataset.Sv.values)
    w._set_project_dirty(False)
    w.echogram.set_view_state(.1, .8, .2, .9)
    yield w
    w._set_project_dirty(False)
    w.close()


def _view(renderer):
    return renderer._zoom_x, renderer._zoom_y, renderer._offset_x, renderer._offset_y


def _rows(w):
    table = w.region_table
    return [
        tuple(table.item(i, j).text() for j in range(table.columnCount()))
        for i in range(table.rowCount())
    ]


def _assert_raw(w):
    assert "Sv_corrected" not in w._ds_Sv
    assert w._current_channel not in w._channel_corrected
    assert not w._noise_applied
    assert not w.plot_card.btn_sv_clean.isEnabled()
    assert not w.plot_card.btn_sv_clean.isChecked()
    assert w.plot_card.btn_sv_raw.isChecked()
    np.testing.assert_allclose(w.echogram.get_data(), w._ds_Sv.Sv.values[0])


def test_manual_mask_identity_and_raw_ownership(dataset):
    original = dataset.copy(deep=True)
    mask = np.zeros((8, 6), dtype=bool)
    assert apply_manual_mask(dataset, None) is dataset
    assert apply_manual_mask(dataset, mask) is dataset
    mask[0, 0] = True
    result = apply_manual_mask(dataset, mask)
    assert dataset.identical(original)
    assert result.Sv.identical(original.Sv)
    assert np.isnan(result.Sv_corrected.values[:, 0, 0]).all()
    assert not np.shares_memory(result.Sv_corrected.values, dataset.Sv.values)
    assert apply_manual_mask(result, np.zeros_like(mask)) is result


def test_preserve_view_only_for_same_grid(app):
    renderer = EchogramRenderer()
    changes = Mock()
    renderer.data_changed.connect(changes)
    renderer.set_data(np.ones((8, 6)), preserve_view=True)
    renderer.set_view_state(.25, .75, .2, .8)
    view = _view(renderer)
    renderer._texture_dirty = False
    renderer.set_data(np.zeros((8, 6)), preserve_view=True)
    assert _view(renderer) == view
    assert renderer._texture_dirty and not renderer.get_data().any()
    assert changes.call_count == 1
    renderer.set_data(np.ones((8, 6)))
    assert renderer.get_view_state() == pytest.approx((0, 1, 0, 1))
    renderer.set_view_state(.25, .75, .2, .8)
    renderer.set_data(np.ones((8, 7)), preserve_view=True)
    assert renderer.get_view_state() == pytest.approx((0, 1, 0, 1))
    assert changes.call_count == 3
    renderer.close()


def test_incremental_raw_mean_nan_and_comparison(window, dataset, monkeypatch):
    w = window
    original = dataset.Sv.copy(deep=True)
    view = _view(w.echogram)
    grid = w.echogram.target_grid
    w._on_noise_policy_changed(Qt.Checked)
    w._add_noise_region(1, 1, 2, 2)
    assert "noise" in w._stale_results
    assert w._project_dirty and w._noise_applied
    assert {"bottom", "schools", "integration", "real_sed"} <= w._stale_results
    assert np.isnan(w.echogram.get_data()[1, 1])
    # 模拟已有自动去噪值，重叠框必须统计原始 Sv，框外保留校正结果。
    auto = w._ds_Sv.assign(Sv_corrected=w._ds_Sv.Sv_corrected - 4)
    w._on_noise_removed(auto)
    monkeypatch.setattr(processing_handlers, "NoiseRemovalWorker", Mock(side_effect=AssertionError))
    w._add_noise_region(2, 3, 1, 1)
    expected = 10 * np.log10((1e-4 + 1e-6) / 2)
    assert w._noise_regions[2]["mean_sv"] == pytest.approx(expected)
    assert _rows(w)[1][-1] == f"{expected:.1f}"
    assert w._channel_corrected["A"].values[0, 0, 0] == -64
    assert np.isnan(w._channel_corrected["A"].values[0, 1, 2])
    assert "noise" not in w._stale_results
    w._add_noise_region(6, 4, 8, 6)
    assert np.isnan(w._noise_regions[3]["mean_sv"])
    assert _rows(w)[2][-1] == "--"
    assert w.plot_card.btn_sv_clean.isChecked()
    w.plot_card.btn_sv_raw.click()
    assert w.echogram.get_data()[1, 1] == -40 and _view(w.echogram) == view
    w.plot_card.btn_sv_clean.click()
    assert np.isnan(w.echogram.get_data()[1, 1]) and _view(w.echogram) == view
    assert w.echogram.target_grid is grid
    assert dataset.Sv.identical(original) and w._ds_Sv_analysis is None
    w._start_worker.assert_not_called()


@pytest.mark.parametrize("policy", [False, None])
def test_overlapping_boxes_delete_and_last_box_cleanup(window, policy):
    w = window
    w._noise_enabled = policy
    view = _view(w.echogram)
    w._add_noise_region(0, 0, 3, 3)
    w._add_noise_region(2, 2, 5, 5)
    w._set_project_dirty(False)
    w.region_browser.region_deleted.emit(1)
    mask = np.zeros((8, 6), dtype=bool)
    mask[2:5, 2:5] = True
    assert w._project_dirty
    np.testing.assert_array_equal(w._noise_mask_manual, mask)
    np.testing.assert_array_equal(w.echogram._noise_mask, mask)
    assert np.isnan(w.echogram.get_data()[2, 2]) and w.echogram.get_data()[1, 1] == -40
    w._on_region_deleted(2)
    assert w._noise_mask_manual is None and not _rows(w)
    _assert_raw(w)
    assert _view(w.echogram) == view


def test_automatic_restoration_uses_latest_boxes_and_policy(window, monkeypatch):
    w = window
    start = Mock(return_value=True)
    monkeypatch.setattr(w, "_start_worker", start)
    w._on_noise_policy_changed(Qt.Checked)
    w._add_noise_region(0, 0, 2, 2)
    start.assert_not_called()
    w._on_region_deleted(1)
    worker, finish = start.call_args.args
    assert isinstance(worker, NoiseRemovalWorker) and worker.automatic
    w._add_noise_region(3, 3, 5, 5)
    start.assert_called_once()
    auto = w._ds_Sv.assign(Sv_corrected=w._ds_Sv.Sv - 5)
    finish(auto)
    assert w.echogram.get_data()[1, 1] == -45 and np.isnan(w.echogram.get_data()[3, 3])
    w._undo()
    assert start.call_count == 2
    w._on_noise_policy_changed(Qt.Unchecked)
    start.call_args.args[1](auto)
    _assert_raw(w)


def test_automatic_result_cannot_overwrite_another_channel(window, monkeypatch):
    w = window
    start = Mock(return_value=True)
    monkeypatch.setattr(w, "_start_worker", start)
    w._apply_noise_params()
    auto = w._ds_Sv.assign(Sv_corrected=w._ds_Sv.Sv - 5)
    w._activate_channel("B")
    start.call_args.args[1](auto)
    _assert_raw(w)
    assert w._current_channel == "B"
    w._activate_channel("A")
    assert "noise" in w._stale_results


def test_edit_history_restores_exact_rows_and_masks(window):
    w = window
    w._inspect_region(0, 0, 1, 1)
    inspect = _rows(w)
    assert inspect[0][2] == T("region_inspect")
    w._clear_noise_regions()
    assert not w._undo_stack
    w._add_noise_region(0, 0, 3, 3)
    first = _rows(w)
    first_mask = w._noise_mask_manual.copy()
    w._add_noise_region(2, 2, 5, 5)
    both = _rows(w)
    both_mask = w._noise_mask_manual.copy()
    w._on_region_deleted(2)
    second = _rows(w)
    second_mask = w._noise_mask_manual.copy()
    w._clear_noise_regions()
    assert T("msg_noise_cleared") == w.statusbar.lbl_status.text()
    assert _rows(w) == inspect
    history = [(inspect, None), (first, first_mask), (both, both_mask),
               (second, second_mask), (inspect, None)]
    for edit, sequence in [(w._undo, history[-2::-1]), (w._redo, history[1:])]:
        for rows, mask in sequence:
            edit()
            assert _rows(w) == rows
            np.testing.assert_array_equal(w._noise_mask_manual, mask)
            assert list(w._noise_regions) == [int(row[0]) for row in rows[1:]]
            assert len(w._noise_undo_meta) == len(w._undo_stack)
            assert len(w._noise_redo_meta) == len(w._redo_stack)
            for action, data in w._undo_stack + w._redo_stack:
                assert action == "noise_mask"
                assert data is None or isinstance(data, np.ndarray)
    w._undo()
    w._on_line_undo_recorded("bottom", np.zeros(8))
    assert not w._redo_stack and not w._noise_redo_meta
    w._add_noise_region(0, 0, 1, 1)
    assert list(w._noise_regions) == [3, 4]
    w._on_region_deleted(1)
    assert list(w._noise_regions) == [3, 4] and len(_rows(w)) == 2


@pytest.mark.parametrize("initial, state", [(False, Qt.Checked), (None, Qt.Checked),
                                             (None, Qt.Unchecked), (True, Qt.Unchecked)])
def test_policy_is_manual_and_dirty(window, initial, state):
    w = window
    view = _view(w.echogram)
    w._noise_enabled = initial
    w._on_noise_removed(w._ds_Sv.assign(Sv_corrected=w._ds_Sv.Sv - 5))
    w._noise_mask_manual = np.zeros((8, 6), dtype=bool)
    w._set_project_dirty(False)
    w._on_noise_policy_changed(state)
    assert w._project_dirty and w._noise_enabled is (state == Qt.Checked)
    assert _view(w.echogram) == view
    if state == Qt.Unchecked:
        _assert_raw(w)
    else:
        assert "noise" in w._stale_results
    w._set_project_dirty(False)
    w._on_noise_policy_changed(state)
    assert not w._project_dirty
    w._start_worker.assert_not_called()


def test_uncheck_retains_manual_only_and_empty_worker_result_clears_cache(window):
    w = window
    w._noise_enabled = True
    w._on_noise_removed(w._ds_Sv.assign(Sv_corrected=w._ds_Sv.Sv - 5))
    w._add_noise_region(1, 1, 2, 2)
    w._on_noise_policy_changed(Qt.Unchecked)
    assert w.plot_card.btn_sv_clean.isChecked() and w._noise_applied
    assert w.echogram.get_data()[0, 0] == -60 and np.isnan(w.echogram.get_data()[1, 1])
    w._on_noise_removed(w._ds_Sv.drop_vars("Sv_corrected"))
    _assert_raw(w)


def test_legacy_reopen_resets_checkbox_without_processing(window, dataset):
    checkbox = window.property_panel.processing.chk_noise_enabled
    for policy, state in [(True, Qt.Checked), (False, Qt.Unchecked), (None, Qt.PartiallyChecked)]:
        project = EpProject()
        project.processing_state = {"noise_enabled": policy}
        assert window._on_project_loaded(dataset, project)
        assert checkbox.checkState() == state
        assert not window._project_dirty
        window._start_worker.assert_not_called()


@pytest.mark.parametrize("channel_state", [True, False])
@pytest.mark.parametrize("nonempty", [True, False])
def test_reopen_mask_only_and_channel_isolation(window, dataset, channel_state, nonempty):
    w = window
    w._add_noise_region(1, 1, 2, 2)
    project = EpProject()
    project.processing_state = {"noise_enabled": False}
    project.selected_channel_id = "A"
    base = np.zeros((8, 6), dtype=bool)
    base[0, 0] = nonempty
    project.noise_mask = base
    if channel_state:
        project.channel_states["A"] = {"noise_mask": base, "noise_enabled": False}
    assert w._on_project_loaded(dataset, project)
    assert not _rows(w) and not w._noise_regions and not w._undo_stack
    np.testing.assert_array_equal(w._noise_base_mask, base)
    assert not np.shares_memory(w._noise_base_mask, w._noise_mask_manual)
    if not nonempty:
        _assert_raw(w)
    w._add_noise_region(0, 0, 2, 2)
    rows = _rows(w)
    w._clear_noise_regions()
    w._undo()
    assert _rows(w) == rows
    w._activate_channel("B")
    assert not _rows(w) and not w._noise_regions and w._noise_base_mask is None
    assert not w._noise_undo_meta and not w._noise_redo_meta
    w._add_noise_region(2, 2, 4, 4)
    b_rows = _rows(w)
    w._activate_channel("A")
    assert _rows(w) == rows
    assert len(w._noise_undo_meta) == len(w._noise_redo_meta) == 1
    w._redo()
    assert not _rows(w) and w._noise_base_mask is None
    w._undo()
    w._on_region_deleted(int(rows[0][0]))
    np.testing.assert_array_equal(w._noise_mask_manual, base)
    assert not w._noise_redo_meta
    w._activate_channel("B")
    assert _rows(w) == b_rows and w._noise_base_mask is None


def test_ep_roundtrip_history_is_mask_only(window, dataset, tmp_path):
    w = window
    w._add_noise_region(0, 0, 2, 2)
    base = w._noise_mask_manual.copy()
    w._add_noise_region(2, 2, 4, 4)
    both = w._noise_mask_manual.copy()
    w._undo()
    project = EpProject()
    w._copy_gui_state_to_project(project)
    assert "_noise_session" not in project.channel_states["A"]
    path = project.save(tmp_path / "noise.ep")
    with h5py.File(path) as f:
        assert f["metadata"].attrs["version"] == "1.3"
        group = f["channels/channel_0000"]
        assert "noise_regions" not in group and "_noise_session" not in group
        assert set(group["redo_stack/0"]) == {"data"}
    w._on_project_loaded(dataset, EpProject.load(path), path)
    assert not _rows(w) and not w._noise_regions
    np.testing.assert_array_equal(w._noise_base_mask, base)
    w._redo()
    assert not _rows(w)
    np.testing.assert_array_equal(w._noise_base_mask, both)
    w._undo()
    np.testing.assert_array_equal(w._noise_base_mask, base)
    w._undo()
    assert not _rows(w) and w._noise_base_mask is None
    _assert_raw(w)


def test_noise_policy_checkbox_click_skips_indeterminate_state(window):
    box = window.property_panel.processing.chk_noise_enabled
    box.setCheckState(Qt.Unchecked)
    box.nextCheckState()
    assert box.checkState() == Qt.Checked
    box.nextCheckState()
    assert box.checkState() == Qt.Unchecked
    # Legacy indeterminate state resolves cleanly to Checked on a single click.
    box.setCheckState(Qt.PartiallyChecked)
    box.nextCheckState()
    assert box.checkState() == Qt.Checked


def test_undo_noise_mask_handles_missing_meta_gracefully(window):
    w = window
    w._add_noise_region(0, 0, 2, 2)
    assert w._noise_undo_meta
    w._noise_undo_meta.clear()
    w._undo()
    assert w._noise_mask_manual is None
    assert w._noise_base_mask is None
    assert w._noise_regions == {}
    assert not _rows(w)


def test_apply_noise_params_automatic_marks_project_dirty(window, tmp_path):
    w = window
    w._current_raw_files = [tmp_path / "a.raw"]
    w._noise_enabled = False
    w._set_project_dirty(False)
    w._start_worker = lambda *_a, **_kw: True
    w._apply_noise_params(automatic=True)
    assert w._noise_enabled is True
    assert w._project_dirty is True
