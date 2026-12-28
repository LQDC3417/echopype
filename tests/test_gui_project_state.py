from pathlib import Path

import numpy as np
import pandas as pd

from src.core.ep_project import EpProject
from src.core.lines import LineManager
from src.core.region import AnalysisRegion
from src.gui.handlers import file_handlers
from src.gui.handlers.file_handlers import FileMixin


class _StatusBar:
    def __init__(self):
        self.message = ""

    def set_status(self, message):
        self.message = message


class _Echogram:
    def __init__(self):
        self.bottom = object()
        self.noise = object()
        self.school = object()
        self.lines = None
        self.colormap = None
        self.single_targets = None

    def set_bottom_line(self, value):
        self.bottom = value

    def set_noise_mask(self, value):
        self.noise = value

    def set_school_mask(self, value):
        self.school = value

    def set_lines(self, lines):
        self.lines = lines

    def set_colormap(self, name, vmin, vmax):
        self.colormap = (name, vmin, vmax)

    def set_analysis_region_enabled(self, enabled):
        self.analysis_region_enabled = enabled

    def set_single_targets(self, value):
        self.single_targets = value


class _Toolbar:
    def __init__(self):
        self.lines = None

    def set_editable_lines(self, lines):
        self.lines = list(lines)


class _StatsDialog:
    def __init__(self):
        self.schools = None
        self.integration = None
        self.sed_grid = None

    def update_schools(self, value):
        self.schools = value

    def update_integration(self, value):
        self.integration = value

    def update_real_sed(self, value):
        self.sed_grid = value


class _Host(FileMixin):
    pass


class _RunningWorker:
    def isRunning(self):
        return True


def _host():
    host = _Host()
    host.echogram = _Echogram()
    host.echo_toolbar = _Toolbar()
    host.statusbar = _StatusBar()
    host._config = {}
    host._surface_depth_m = 2.0
    host._noise_mask_manual = None
    host._bottom_line = None
    host._bottom_manually_edited = False
    host._schools_mask = None
    host._schools_df = None
    host._integration_df = None
    host._real_sed_df = None
    host._real_sed_grid_df = None
    host.stats_dialog = _StatsDialog()
    host._ds_Sv_analysis = None
    host._analysis_region_enabled = False
    host.line_manager = LineManager()
    host.analysis_region = None
    host.display_settings = {"colormap": "jet", "vmin": -90.0, "vmax": -30.0}
    host._active_line_id = LineManager.SURFACE_ID
    return host


def test_save_project_copies_complete_gui_state(tmp_path, monkeypatch):
    raw_path = tmp_path / "source.raw"
    raw_path.write_bytes(b"raw")
    output = tmp_path / "state.ep"
    host = _host()
    host._current_raw_files = [raw_path]
    host.line_manager.set_offset("surface", 7.5)
    host.line_manager.set_line_data("bottom", [20.0, 21.0], kind="manual")
    host.line_manager.add_line("custom", "Custom", reference_id="bottom", offset_m=-1.5)
    host.analysis_region = AnalysisRegion("surface", "bottom")
    host._analysis_region_enabled = False
    host.display_settings = {"colormap": "inferno", "vmin": -82.0, "vmax": -28.0}
    host._real_sed_df = pd.DataFrame(
        {"target_id": [1], "ping_idx": [3], "range_m": [12.5], "ts_db": [-55.5]}
    )
    host._real_sed_grid_df = pd.DataFrame({"interval": [0], "n_targets": [1]})

    monkeypatch.setattr(
        file_handlers.QFileDialog,
        "getSaveFileName",
        lambda *_args, **_kwargs: (str(output), "EP Project (*.ep)"),
    )
    monkeypatch.setattr(file_handlers, "_save_recent", lambda _path: None)

    FileMixin._save_project(host)
    loaded = EpProject.load(output)

    assert loaded.line_manager.get("surface").offset_m == 7.5
    assert loaded.line_manager.get("custom").offset_m == -1.5
    assert loaded.analysis_region == AnalysisRegion("surface", "bottom")
    assert loaded.analysis_region_enabled is False
    assert loaded.display_settings == {"colormap": "inferno", "vmin": -82.0, "vmax": -28.0}
    np.testing.assert_allclose(loaded.bottom_line, [20.0, 21.0])
    pd.testing.assert_frame_equal(loaded.sed_df, host._real_sed_df)
    pd.testing.assert_frame_equal(loaded.sed_grid_df, host._real_sed_grid_df)


def test_restore_project_copies_new_state_into_gui():
    project = EpProject()
    project.line_manager.set_offset("surface", 6.5)
    project.line_manager.set_line_data("bottom", [25.0, 26.0], kind="detected")
    project.line_manager.add_line("custom", "Custom", reference_id="bottom", offset_m=-2.0)
    project.analysis_region = AnalysisRegion("surface", "bottom")
    project.analysis_region_enabled = False
    project.display_settings = {"colormap": "gray", "vmin": -75.0, "vmax": -25.0}
    project.surface_depth = 6.5
    project.bottom_line = np.array([25.0, 26.0], dtype=np.float32)
    host = _host()

    FileMixin._restore_project_gui_state(host, project)

    assert host.line_manager is not project.line_manager
    assert host.line_manager.get("custom").offset_m == -2.0
    assert host.analysis_region == AnalysisRegion("surface", "bottom")
    assert host._analysis_region_enabled is False
    assert host.display_settings == {"colormap": "gray", "vmin": -75.0, "vmax": -25.0}
    assert host._surface_depth_m == 6.5
    np.testing.assert_allclose(host._bottom_line, [25.0, 26.0])
    assert host.echogram.colormap == ("gray", -75.0, -25.0)
    assert host.echogram.analysis_region_enabled is False
    assert [line.id for line in host.echo_toolbar.lines] == ["surface", "bottom", "custom"]


def test_restore_project_results_keeps_sed_targets_separate_from_grid():
    host = _host()
    project = EpProject()
    targets = pd.DataFrame(
        {"target_id": [1], "ping_idx": [3], "range_m": [12.5], "ts_db": [-55.5]}
    )
    grid = pd.DataFrame({"interval": [0], "n_targets": [1]})
    schools = pd.DataFrame({"school_id": [1]})
    integration = pd.DataFrame({"mean_Sv": [-60.0]})
    project.sed_df = targets
    project.sed_grid_df = grid
    project.schools_df = schools
    project.integration_df = integration

    FileMixin._restore_project_results(host, project)

    pd.testing.assert_frame_equal(host._real_sed_df, targets)
    pd.testing.assert_frame_equal(host._real_sed_grid_df, grid)
    assert host.echogram.single_targets is targets
    assert host.stats_dialog.sed_grid is grid
    assert host.stats_dialog.schools is schools
    assert host.stats_dialog.integration is integration


def test_reset_analysis_state_resets_project_gui_state():
    host = _host()
    host._analysis_region_enabled = True
    host.echogram.set_analysis_region_enabled(True)
    host.line_manager.set_offset("surface", 8.0)
    host.line_manager.add_line("custom", "Custom", reference_id="surface")
    host.analysis_region = AnalysisRegion("surface", "custom")
    host.display_settings = {"colormap": "gray", "vmin": -70.0, "vmax": -20.0}
    host._active_line_id = "custom"
    host._surface_depth_m = 8.0
    host._current_project_path = Path("old.ep")
    host._undo_stack = [("noise_mask", object())]
    host._redo_stack = [("noise_mask", object())]

    FileMixin._reset_analysis_state(host)

    assert [line.id for line in host.line_manager] == ["zero", "surface"]
    assert host.analysis_region is None
    assert host._analysis_region_enabled is False
    assert host.echogram.analysis_region_enabled is False
    assert host.display_settings == {"colormap": "jet", "vmin": -90.0, "vmax": -30.0}
    assert host._active_line_id == "surface"
    assert host._surface_depth_m == 2.0
    assert host._current_project_path is None
    assert host._undo_stack == []
    assert host._redo_stack == []
    assert host.echogram.lines == {}
    assert host.echogram.colormap == ("jet", -90.0, -30.0)


def test_new_project_refuses_switch_while_worker_is_running(monkeypatch):
    host = _host()
    worker = _RunningWorker()
    host._current_worker = worker
    monkeypatch.setattr(
        file_handlers.QFileDialog,
        "getOpenFileNames",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("dialog opened")),
    )

    host._new_project()

    assert host._current_worker is worker
    assert "后台任务" in host.statusbar.message


def test_open_project_refuses_switch_while_worker_is_running(monkeypatch):
    host = _host()
    worker = _RunningWorker()
    host._current_worker = worker
    monkeypatch.setattr(
        file_handlers.QFileDialog,
        "getOpenFileName",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("dialog opened")),
    )

    host._open_project()

    assert host._current_worker is worker
    assert "后台任务" in host.statusbar.message


def test_unsaved_changes_prompt_blocks_cancel_and_accepts_save_or_discard(monkeypatch):
    host = _host()
    host._project_dirty = True
    host._save_project = lambda: True

    monkeypatch.setattr(
        file_handlers.QMessageBox,
        "question",
        lambda *_args, **_kwargs: file_handlers.QMessageBox.Cancel,
    )
    assert FileMixin._confirm_unsaved_changes(host) is False

    monkeypatch.setattr(
        file_handlers.QMessageBox,
        "question",
        lambda *_args, **_kwargs: file_handlers.QMessageBox.Discard,
    )
    assert FileMixin._confirm_unsaved_changes(host) is True

    monkeypatch.setattr(
        file_handlers.QMessageBox,
        "question",
        lambda *_args, **_kwargs: file_handlers.QMessageBox.Save,
    )
    assert FileMixin._confirm_unsaved_changes(host) is True


def test_invalid_config_preserves_current_config(monkeypatch):
    host = _host()
    original = host._config
    monkeypatch.setattr(file_handlers.QFileDialog, "getOpenFileName", lambda *a: ("bad.yaml", ""))
    monkeypatch.setattr(file_handlers, "load_config", lambda p: {"processing": []})
    warnings = []
    monkeypatch.setattr(file_handlers.QMessageBox, "warning", lambda *a: warnings.append(a[-1]))
    host._open_config()
    assert host._config is original
    assert warnings


def test_partial_project_load_preserves_current_analysis():
    from src.gui.workers import MergeResult, FileFailure
    host = _host()
    host._current_project_path = Path("original.ep")
    host.line_manager.set_offset("surface", 8.0)
    host.statusbar.hide_progress = lambda: None
    messages = []
    host._append_error_message = messages.append
    result = MergeResult(None, ("good.raw",), (FileFailure("bad.raw", "open", "bad", "trace"),))
    host._on_project_loaded(result, EpProject(), Path("other.ep"))
    assert host._current_project_path == Path("original.ep")
    assert host.line_manager.get("surface").offset_m == 8.0
    assert messages


def test_new_project_keeps_current_state_until_import_succeeds(monkeypatch):
    host = _host()
    host._current_worker = None
    host._current_raw_files = [Path("old.raw")]
    host.line_manager.set_offset("surface", 8.0)
    host.statusbar.show_progress = lambda *a: None
    host.statusbar.set_progress_value = lambda *a: None
    host._start_worker = lambda *a: True
    monkeypatch.setattr(file_handlers.QFileDialog, "getOpenFileNames", lambda *a: (["new.raw"], ""))
    host._new_project()
    assert host._current_raw_files == [Path("old.raw")]
    assert host.line_manager.get("surface").offset_m == 8.0


def test_edit_survey_info_dirty_flag_and_cancel_guards(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from src.gui import main_window as mw_mod
    from src.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    del app
    window = MainWindow()
    try:
        window._current_raw_files = [Path("saved.raw")]
        window._config["reservoir"] = {"name": "原始水库", "region": "东库"}
        window._set_project_dirty(False)

        # 1. 第一个框取消
        answers = iter([("新名字", False)])
        monkeypatch.setattr(mw_mod.QInputDialog, "getText", lambda *_a, **_kw: next(answers))
        window._edit_survey_info()
        assert window._config["reservoir"] == {"name": "原始水库", "region": "东库"}
        assert window._project_dirty is False
        assert window.isWindowModified() is False

        # 2. 第一个框空白
        answers = iter([("   ", True)])
        monkeypatch.setattr(mw_mod.QInputDialog, "getText", lambda *_a, **_kw: next(answers))
        window._edit_survey_info()
        assert window._config["reservoir"] == {"name": "原始水库", "region": "东库"}
        assert window._project_dirty is False

        # 3. 第二个框取消（即便第一个框输入了新名称）
        answers = iter([("改一半的名字", True), ("新区域", False)])
        monkeypatch.setattr(mw_mod.QInputDialog, "getText", lambda *_a, **_kw: next(answers))
        window._edit_survey_info()
        assert window._config["reservoir"] == {"name": "原始水库", "region": "东库"}
        assert window._project_dirty is False

        # 4. 内容无实质变化直接确认
        answers = iter([(" 原始水库 ", True), (" 东库 ", True)])
        monkeypatch.setattr(mw_mod.QInputDialog, "getText", lambda *_a, **_kw: next(answers))
        window._edit_survey_info()
        assert window._config["reservoir"] == {"name": "原始水库", "region": "东库"}
        assert window._project_dirty is False

        # 5. 实际修改名称或地点 -> 标脏且同步窗口修改标记
        answers = iter([("丹江口调查", True), ("库心", True)])
        monkeypatch.setattr(mw_mod.QInputDialog, "getText", lambda *_a, **_kw: next(answers))
        window._edit_survey_info()
        assert window._config["reservoir"] == {"name": "丹江口调查", "region": "库心"}
        assert window._project_dirty is True
        assert window.isWindowModified() is True
    finally:
        window._set_project_dirty(False)
        window.close()


def test_edit_survey_info_protects_all_switch_and_close_entries(tmp_path, monkeypatch):
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QApplication, QMessageBox

    from src.gui import main_window as mw_mod
    from src.gui.main_window import MainWindow

    QApplication.instance() or QApplication([])
    raw_path = tmp_path / "survey.raw"
    raw_path.write_bytes(b"raw")
    ep_path = tmp_path / "survey.ep"
    window = MainWindow()
    try:
        window._current_raw_files = [raw_path]
        window._config["reservoir"] = {"name": "初始", "region": "北岸"}
        window._set_project_dirty(False)

        answers = iter([("修改后调查", True), ("南岸", True)])
        monkeypatch.setattr(mw_mod.QInputDialog, "getText", lambda *_a, **_kw: next(answers))
        window._edit_survey_info()
        assert window._project_dirty is True

        # Cancel 拦截全部四个入口
        monkeypatch.setattr(
            file_handlers.QMessageBox,
            "question",
            lambda *_a, **_kw: QMessageBox.Cancel,
        )
        close_ev = QCloseEvent()
        window.closeEvent(close_ev)
        assert not close_ev.isAccepted()

        monkeypatch.setattr(
            file_handlers.QFileDialog,
            "getOpenFileNames",
            lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("should not open")),
        )
        monkeypatch.setattr(
            file_handlers.QFileDialog,
            "getOpenFileName",
            lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("should not open")),
        )
        window._new_project()
        window._open_project()
        window._open_recent(str(ep_path))
        assert window._config["reservoir"] == {"name": "修改后调查", "region": "南岸"}

        # 选择 Save 但保存对话框取消时同样阻止关闭
        monkeypatch.setattr(
            file_handlers.QMessageBox,
            "question",
            lambda *_a, **_kw: QMessageBox.Save,
        )
        monkeypatch.setattr(
            file_handlers.QFileDialog,
            "getSaveFileName",
            lambda *_a, **_kw: ("", "EP Project (*.ep)"),
        )
        close_cancel_save = QCloseEvent()
        window.closeEvent(close_cancel_save)
        assert not close_cancel_save.isAccepted()
        assert window._project_dirty is True

        # 选择 Save 且保存成功 -> 清脏，重开 .ep 信息一致
        monkeypatch.setattr(
            file_handlers.QFileDialog,
            "getSaveFileName",
            lambda *_a, **_kw: (str(ep_path), "EP Project (*.ep)"),
        )
        monkeypatch.setattr(file_handlers, "_save_recent", lambda _p: None)
        assert window._confirm_unsaved_changes() is True
        assert window._project_dirty is False

        loaded = EpProject.load(ep_path)
        assert loaded.config["reservoir"] == {"name": "修改后调查", "region": "南岸"}
    finally:
        window._set_project_dirty(False)
        window.close()


def test_display_and_noop_guards_for_dirty_state():
    from PySide6.QtWidgets import QApplication

    from src.gui.main_window import MainWindow

    QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        window._current_raw_files = [Path("saved.raw")]
        window._set_project_dirty(False)

        # 无变化重设显示设置、无鱼群清除、同值表线变更均不误标脏
        window._apply_display_settings(
            window.display_settings["colormap"],
            window.display_settings["vmin"],
            window.display_settings["vmax"],
        )
        assert window._project_dirty is False

        window._clear_schools()
        assert window._project_dirty is False

        window._on_surface_line_changed(window._surface_depth_m)
        assert window._project_dirty is False

        # 右侧显示设置面板变更信号已接线，修改色阶会同步并标脏
        window.property_panel.display.combo_cmap.setCurrentText("inferno")
        assert window.display_settings["colormap"] == "inferno"
        assert window._project_dirty is True

        # _save_file_state 在无 merged 缓存时仍可靠标脏
        window._set_project_dirty(False)
        window._file_cache.clear()
        window._save_file_state()
        assert window._project_dirty is True
    finally:
        window._set_project_dirty(False)
        window.close()
