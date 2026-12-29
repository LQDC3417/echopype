"""淡水调查导航的源文件、流程信号及任务状态。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from src.gui.left_panel import LeftPanel


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_survey_navigation_tracks_sources_and_emits_actions(qapp):
    panel = LeftPanel()
    actions = []
    panel.workflow_requested.connect(actions.append)
    try:
        panel.workflow_buttons["import"].click()
        panel.workflow_buttons["integration"].click()
        assert actions == ["import"]
        panel.update_survey(
            ["D:/survey/first.raw", "D:/survey/second.raw"],
            {"reservoir": {"name": "测试水库"}},
            has_data=True,
            project_path="D:/survey/test.ep",
        )
        assert panel.project_summary.text() == "测试水库"
        assert panel.project_summary.toolTip() == "D:/survey/test.ep"
        assert panel.file_list.count() == 2
        assert panel.file_list.item(1).text() == "02  second.raw"
        assert panel.file_list.item(1).data(Qt.ItemDataRole.UserRole) == "D:/survey/second.raw"
        assert "待检查质量与分析区域" in panel.survey_status.text()
        for key in ("quality", "region", "integration", "save", "survey"):
            panel.workflow_buttons[key].click()
        assert actions == ["import", "quality", "region", "integration", "save", "survey"]

        panel.update_survey(has_data=True, busy=True)
        assert all(not button.isEnabled() for button in panel.workflow_buttons.values())
        panel.workflow_buttons["save"].click()
        assert len(actions) == 6
        assert "正在处理" in panel.survey_status.text()

        panel.update_survey(has_data=True, has_results=True)
        assert "已有分析结果" in panel.survey_status.text()
        panel.update_survey(
            has_data=True, has_results=True, stale_results=["回声积分"],
            status_text="底线已修改",
        )
        assert "待重算：回声积分" in panel.survey_status.text()
        assert "底线已修改" in panel.survey_status.text()
        panel.update_survey()
        assert panel.file_list.count() == 0
        assert panel.project_summary.text() == "当前无项目"
        assert not panel.workflow_buttons["save"].isEnabled()
    finally:
        panel.close()


def test_survey_navigation_preserves_variable_api(qapp):
    panel = LeftPanel()
    try:
        data = object()
        panel.add_variable("38 kHz", data)
        assert panel.get_current_data() is data
        panel.update_survey(has_data=True)
        assert panel.get_current_data() is data
        panel.clear_variables()
        assert panel.get_current_data() is None
    finally:
        panel.close()


def test_saved_snapshot_reopens_with_mask_and_unverified_results(qapp, tmp_path):
    import numpy as np
    import pandas as pd
    import xarray as xr
    from src.core.ep_project import EpProject
    from src.gui.main_window import MainWindow

    project = EpProject(config={"reservoir": {"name": "淡水验证"}, "integration": {"esu_size": 25}})
    project.line_manager.set_line_data("bottom", [8., 8.], kind="manual")
    project.noise_mask = np.array([[True, False], [False, False]])
    project.processing_state = {"noise_applied": True}
    project.integration_df = pd.DataFrame({"mean_Sv": [-50.]})
    path = project.save(tmp_path / "survey.ep")
    ds = xr.Dataset({"Sv": (("ping_time", "range_sample"), np.full((2, 2), -50.))},
                    coords={"ping_time": pd.date_range("2026-01-01", periods=2, freq="s"),
                            "range_sample": [0, 1], "echo_range": ("range_sample", [3., 4.])})
    window = MainWindow()
    try:
        window._on_project_loaded(ds, EpProject.load(path), path)
        window._refresh_workbench()
        assert window._bottom_manually_edited
        assert {"integration", "noise"} <= window._stale_results
        assert np.isnan(window._ds_Sv.Sv_corrected.values[0, 0])
        assert np.isnan(window.echogram.get_data()[0, 0])
        assert np.isfinite(ds.Sv.values).all()
        assert window.left_panel.project_summary.text() == "淡水验证"
        assert "25 pings" in window.left_panel.survey_status.text()
        snapshot = EpProject()
        window._copy_gui_state_to_project(snapshot)
        assert snapshot.processing_state["noise_applied"] is False
    finally:
        window.close()


def test_channel_switch_uses_channel_data_and_clears_old_overlays(qapp):
    import numpy as np
    import pandas as pd
    import xarray as xr

    from src.gui.main_window import MainWindow

    ds = xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"),
                np.array([[[-50., -51.], [-52., -53.]],
                          [[-60., -61.], [-62., -63.]]]))},
        coords={"channel": ["A", "B"], "ping_time": [0, 1],
                "range_sample": [0, 1], "echo_range": ("range_sample", [3., 4.])},
    )
    window = MainWindow()
    try:
        window._apply_sv_to_display(ds, ds.Sv.values)
        window.echogram._grid_cells = [{}]
        targets = pd.DataFrame([dict(ping_idx=0, sample_idx=0, ts_db=-42.)])
        window.echogram.set_single_targets(targets)
        assert window.sed_echogram.get_data() is targets

        window._activate_channel("B")
        np.testing.assert_array_equal(window.echogram.get_data(), ds.Sv.sel(channel="B").values)
        assert window.echogram._grid_cells is None
        assert window.sed_echogram.get_data() is None

        window._noise_mask_manual = np.array([[True, False], [False, False]])
        window._activate_channel("A")
        window._activate_channel("B")
        assert np.isnan(window.echogram.get_data()[0, 0])
        assert np.isnan(window._variable_cache["Sv_corrected"][0, 0])
        assert np.isfinite(window._ds_Sv["Sv"].values).all()
    finally:
        window.close()


def test_old_project_mask_on_different_merge_grid_keeps_current_project(qapp):
    import numpy as np
    import xarray as xr
    from src.core.ep_project import EpProject
    from src.gui.main_window import MainWindow

    window = MainWindow()
    before = window._ds_Sv
    project = EpProject()
    project.noise_mask = np.zeros((2, 2), dtype=bool)
    ds = xr.Dataset({"Sv": (("ping_time", "range_sample"), np.zeros((2, 3)))})
    try:
        window._on_project_loaded(ds, project)
        assert window._ds_Sv is before
    finally:
        window.close()


def test_cross_channel_line_undo_redo_is_isolated_across_all_entries_and_ep_reopen(qapp, tmp_path, monkeypatch):
    import numpy as np
    import pandas as pd
    import xarray as xr
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QMenu

    from src.core.ep_project import EpProject
    from src.gui.main_window import MainWindow
    from src.gui.toolbars import MouseMode

    captured_menus = []
    monkeypatch.setattr(
        QMenu,
        "exec_",
        lambda self, _pos: (captured_menus.append([a.text() for a in self.actions() if a.text()]), None)[1],
    )

    ping_times = pd.date_range("2026-01-01", periods=6, freq="s")
    echo_range = np.linspace(0.0, 20.0, 21)
    ds = xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"), np.full((2, 6, 21), -50.0, dtype=np.float32))},
        coords={
            "channel": ["A", "B"],
            "ping_time": ping_times,
            "range_sample": np.arange(21),
            "echo_range": ("range_sample", echo_range),
        },
    )
    raw_file = tmp_path / "dual.raw"
    raw_file.write_bytes(b"dual")

    window = MainWindow()
    try:
        window._current_raw_files = [raw_file]
        window._apply_sv_to_display(ds, ds.Sv.values)
        window.echogram.resize(400, 300)
        window.echogram._enable_smoothing = False
        window.echogram.set_mouse_mode(MouseMode.DRAW_BOTTOM.value)

        # 通道 A：初始化三条同名线并各自编辑一次
        window.line_manager.set_line_data("surface", np.full(6, 2.0), ping_times, kind="manual")
        window.line_manager.set_line_data("bottom", np.full(6, 10.0), ping_times, kind="manual")
        window.line_manager.add_line("line_2", "Custom", reference_id="zero", offset_m=0.0)
        window.line_manager.set_line_data("line_2", np.full(6, 6.0), ping_times, kind="manual")
        window._sync_lines_to_renderer()
        a_before = {lid: window.echogram.get_lines()[lid].copy() for lid in ("surface", "bottom", "line_2")}

        a_edited = {}
        for lid, draw_y in (("surface", 4.0), ("bottom", 14.0), ("line_2", 8.0)):
            window._select_active_line(lid)
            window.echogram._save_line_undo()
            window.echogram._bottom_draw_points = [(0.0, draw_y), (5.0, draw_y)]
            window.echogram._apply_drawn_segment()
            a_edited[lid] = window.echogram.get_lines()[lid].copy()
        assert len(window._undo_stack) == 3

        # 切换到通道 B，建立同名三条线（不同值）
        window._activate_channel("B")
        assert window._undo_stack == []
        assert window._redo_stack == []
        assert window.echogram._line_undo_stacks == {}
        assert window.echogram._line_redo_stacks == {}

        window.line_manager.set_line_data("surface", np.full(6, 3.0), ping_times, kind="manual")
        window.line_manager.set_line_data("bottom", np.full(6, 12.0), ping_times, kind="manual")
        window.line_manager.add_line("line_2", "Custom", reference_id="zero", offset_m=0.0)
        window.line_manager.set_line_data("line_2", np.full(6, 7.0), ping_times, kind="manual")
        window._sync_lines_to_renderer()
        b_expected = {lid: window.echogram.get_lines()[lid].copy() for lid in ("surface", "bottom", "line_2")}

        # 分别通过三种撤销/重做入口测试：B 绝不得被 A 的历史污染
        for lid in ("surface", "bottom", "line_2"):
            window._select_active_line(lid)
            window._undo()
            window._redo()
            window.echogram.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Z, Qt.ControlModifier))
            window.echogram.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Y, Qt.ControlModifier))
            assert window.echogram._undo_line() is False
            assert window.echogram._redo_line() is False
            window.echogram._show_context_menu(QPoint(100, 100))
            assert not any("撤销" in text for text in captured_menus[-1])
            assert not any("重做" in text for text in captured_menus[-1])
            np.testing.assert_allclose(window.echogram.get_lines()[lid], b_expected[lid])

        # 切回 A：验证三种入口都能按 A 自己的历史正确撤销/重做
        window._activate_channel("A")
        assert len(window._undo_stack) == 3
        for lid in ("line_2", "bottom", "surface"):
            np.testing.assert_allclose(window.echogram.get_lines()[lid], a_edited[lid])

        # 主窗口撤销 line_2
        window._undo()
        np.testing.assert_allclose(window.echogram.get_lines()["line_2"], a_before["line_2"])
        # 主窗口重做 line_2
        window._redo()
        np.testing.assert_allclose(window.echogram.get_lines()["line_2"], a_edited["line_2"])

        # 渲染器快捷键撤销/重做 bottom
        window._select_active_line("bottom")
        window.echogram.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Z, Qt.ControlModifier))
        np.testing.assert_allclose(window.echogram.get_lines()["bottom"], a_before["bottom"])
        window.echogram.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Y, Qt.ControlModifier))
        np.testing.assert_allclose(window.echogram.get_lines()["bottom"], a_edited["bottom"])

        # 保存为 .ep 并重新打开：各通道线段历史依旧隔离且可恢复
        ep_path = tmp_path / "dual.ep"
        proj = EpProject([raw_file], window._config)
        proj.compute_checksums()
        window._copy_gui_state_to_project(proj)
        proj.save(ep_path)

        reopened = MainWindow()
        try:
            reopened.echogram.resize(400, 300)
            reopened._on_project_loaded(ds, EpProject.load(ep_path), ep_path)
            assert reopened._current_channel == "A"
            assert len(reopened.echogram._line_undo_stacks.get("surface", [])) == 1
            assert len(reopened.echogram._line_undo_stacks.get("bottom", [])) == 1
            assert len(reopened.echogram._line_undo_stacks.get("line_2", [])) == 1

            reopened._undo()
            np.testing.assert_allclose(reopened.echogram.get_lines()["bottom"], a_before["bottom"])

            reopened._activate_channel("B")
            assert reopened.echogram._line_undo_stacks == {}
            assert reopened._undo_stack == []
            for lid in ("surface", "bottom", "line_2"):
                np.testing.assert_allclose(reopened.echogram.get_lines()[lid], b_expected[lid])
            assert reopened.echogram._undo_line() is False
        finally:
            reopened._set_project_dirty(False)
            reopened.close()
    finally:
        window._set_project_dirty(False)
        window.close()
