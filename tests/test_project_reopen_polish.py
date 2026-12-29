"""重开项目时的通道历史状态、RAW 重定位和异步交接。"""

import os
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest
import xarray as xr
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from src.core import acoustic, ep_project, processing
from src.core.ep_project import EpProject
from src.gui.handlers import file_handlers
from src.gui.i18n import T
from src.gui.main_window import MainWindow
from src.gui.workers import FileFailure, MergeResult, VerifyProjectRawWorker


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, monkeypatch):
    monkeypatch.setattr(file_handlers, "_save_recent", Mock())
    win = MainWindow()
    yield win
    win._set_project_dirty(False)
    win.close()
    _wait_for(lambda: win._current_worker is None)


def _wait_for(condition):
    deadline = monotonic() + 8
    while not condition():
        assert monotonic() < deadline, "后台任务未完成"
        QApplication.processEvents()
        sleep(0.005)


@pytest.fixture
def dataset():
    return xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"), np.full((2, 2, 2), -52.0))},
        coords={
            "channel": ["A", "B"], "ping_time": pd.date_range("2026-01-01", periods=2, freq="s"),
            "range_sample": [0, 1], "echo_range": ("range_sample", [3.0, 4.0]),
        },
    )


def _recording(path, contents=b"survey"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    return path


def _save_snapshot(tmp_path):
    raw = _recording(tmp_path / "old" / "first.raw")
    project = EpProject([raw])
    project.compute_checksums()
    project.processing_state = {"noise_enabled": False}
    project.integration_df = pd.DataFrame({"mean_Sv": [-52.0]})
    return project.save(tmp_path / "survey.ep"), raw


def test_all_channels_stale_before_switch_and_after_resave(window, dataset, tmp_path, monkeypatch):
    path, _ = _save_snapshot(tmp_path)
    project = EpProject.load(path)
    project.selected_channel_id = "A"
    project.processing_state["stale_results"] = ["bottom"]
    project.noise_mask = np.array([[False, True], [False, False]])
    for index, channel in enumerate(("A", "B")):
        project.channel_states[channel] = {
            "lines": project.line_manager.to_records(),
            "noise_enabled": True, "noise_applied": True,
            "noise_mask": project.noise_mask,
            "stale_results": [f"prior_{channel}"],
            "schools_df": pd.DataFrame({"school_id": [index]}),
            "integration_df": pd.DataFrame({"mean_Sv": [-52.0 - index]}),
            "sed_df": pd.DataFrame({"ping_idx": [0], "sample_idx": [1], "ts_db": [-55.0]}),
            "sed_grid_df": pd.DataFrame({"n_targets": [1]}),
        }
    project.save(path)
    apply_mask = Mock(wraps=processing.apply_manual_mask)
    monkeypatch.setattr(processing, "apply_manual_mask", apply_mask)
    window._on_project_loaded(dataset, EpProject.load(path), path)
    common = {"schools", "integration", "real_sed", "noise"}
    expected = {"A": common | {"prior_A", "bottom"}, "B": common | {"prior_B"}}
    assert apply_mask.call_count == 1
    assert window._stale_results == expected["A"]
    assert not window._project_dirty
    assert T("msg_project_stale") in window.statusbar.lbl_status.text()
    assert np.isnan(window._ds_Sv.Sv_corrected.values[0, 0, 1])
    for channel, stale in expected.items():
        assert set(window._channel_states[channel]["stale_results"]) == stale

    def check_save(name):
        out = tmp_path / name
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(out), ""))
        assert window._save_project()
        saved = EpProject.load(out)
        assert set(saved.processing_state["stale_results"]) == expected["A"]
        for channel, stale in expected.items():
            assert set(saved.channel_states[channel]["stale_results"]) == stale

    check_save("immediate.ep")
    window._activate_channel("B")
    assert window._stale_results == expected["B"]
    assert T("nav_stale", items="") in window.left_panel.survey_status.text()
    assert T("msg_channel_stale", channel="B") == window.statusbar.lbl_status.text()
    assert window.stats_dialog.school_table.item(0, 0).text() == "1"
    assert window.property_panel.stats.table.item(0, 0).text() == "1"
    clipboard = Mock()
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    monkeypatch.setattr(QMessageBox, "information", Mock())
    window.stats_dialog._copy_rows_to_clipboard(window.stats_dialog.school_table, [0])
    assert clipboard.setText.call_args.args[0].startswith("历史/过期结果 · 通道 B")
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    assert not window.stats_dialog._ensure_result_exportable("schools", "integration", "real_sed")
    assert "过期" in warning.call_args.args[-1]
    window._activate_channel("A")
    assert window._stale_results == expected["A"]
    assert apply_mask.call_count == 2
    assert np.isfinite(dataset.Sv.values).all()
    check_save("after-switch.ep")


def test_channels_only_mark_their_own_results(window, dataset):
    project = EpProject()
    project.selected_channel_id = "B"
    project.processing_state = {"stale_results": ["bottom"]}
    project.channel_states = {
        "A": {"sed_grid_df": pd.DataFrame({"n_targets": [2]})},
        "B": {"schools_df": pd.DataFrame(columns=["school_id"])},
    }
    window._on_project_loaded(dataset, project)
    assert window._current_channel == "B"
    assert window._stale_results == {"schools", "bottom"}
    window._activate_channel("A")
    assert window._stale_results == {"real_sed"}


def test_legacy_stale_includes_grid_only_and_mask(window, dataset, tmp_path):
    path, _ = _save_snapshot(tmp_path)
    project = EpProject.load(path)
    project.noise_mask = np.array([[True, False], [False, False]])
    project.sed_grid_df = pd.DataFrame({"n_targets": [2]})
    project.processing_state.update(noise_applied=True, stale_results=["bottom"])
    project.save(path)
    window._on_project_loaded(dataset, EpProject.load(path), path)
    expected = {"bottom", "noise", "integration", "real_sed"}
    assert window._stale_results == expected
    assert set(window._channel_states["A"]["stale_results"]) == expected
    assert np.isnan(window.echogram.get_data()[0, 0])
    assert np.isfinite(dataset.Sv.values).all()
    window._activate_channel("B")
    assert not window._stale_results
    window._activate_channel("A")
    assert window._stale_results == expected
    assert np.isnan(window.echogram.get_data()[0, 0])


def test_relocation_is_bounded_preserves_checksums_and_disk(tmp_path, monkeypatch):
    valid = _recording(tmp_path / "stay.raw")
    paths = [_recording(tmp_path / "old" / "leg" / f"{i}.raw", bytes([i])) for i in range(3)]
    project = EpProject([valid, *paths])
    project.compute_checksums()
    checksums = project.raw_checksums.copy()
    path = project.save(tmp_path / "initial.ep")
    original = path.read_bytes()
    folder = tmp_path / "new"
    direct = _recording(folder / "0.raw", b"changed")
    _recording(folder / "leg" / "0.raw", bytes([0]))
    nested = _recording(folder / "leg" / "1.raw", bytes([1]))
    _recording(folder / "extra" / "leg" / "2.raw")
    _recording(folder / valid.name)
    for old in paths:
        old.unlink()

    with monkeypatch.context() as patch:
        patch.setattr(ep_project, "_md5", Mock(side_effect=AssertionError("不能重新计算校验和")))
        assert project.find_missing_raw_files() == paths
        assert project.relocate_raw_files(folder) == (2, [paths[2]])
    assert project.raw_files == [valid, direct.resolve(), nested.resolve(), paths[2]]
    assert project.raw_checksums == {
        str(new): checksums[str(old)]
        for new, old in zip(project.raw_files, [valid, *paths], strict=True)
    }
    assert project.verify_raw_files() == (False, [direct, paths[2]])
    assert path.read_bytes() == original
    assert EpProject.load(path).raw_files == [valid, *paths]


def test_classify_raw_files_progress_and_only_hash_recorded(tmp_path, monkeypatch):
    paths = [_recording(tmp_path / f"{i}.raw") for i in range(4)]
    project = EpProject(paths)
    project.compute_checksums()
    paths[0].unlink()
    paths[1].write_bytes(b"changed")
    project.raw_checksums[str(paths[2])] = ""
    hasher = Mock(wraps=ep_project._md5)
    monkeypatch.setattr(ep_project, "_md5", hasher)
    progress = []
    result = project.classify_raw_files(lambda *args: progress.append(args))
    assert result == (paths[:1], paths[1:2])
    assert [call.args[0] for call in hasher.call_args_list] == [paths[1], paths[3]]
    assert progress == [(i, 4, path.name) for i, path in enumerate(paths, 1)]


@pytest.mark.parametrize("problem", ["none", "missing", "mismatch"])
def test_verify_worker_reports_files(tmp_path, problem):
    path, raw = _save_snapshot(tmp_path)
    project = EpProject.load(path)
    if problem == "missing":
        raw.unlink()
    elif problem == "mismatch":
        raw.write_bytes(b"wrong")
    worker = VerifyProjectRawWorker(project)
    results, messages, values, errors = [], [], [], []
    worker.finished.connect(results.append)
    worker.error.connect(errors.append)
    worker.progress.connect(messages.append)
    worker.progress_num.connect(lambda *args: values.append(args))
    worker.run()
    assert not errors
    assert results == [([raw] if problem == "missing" else [],
                        [raw] if problem == "mismatch" else [])]
    assert "[1/1]" in messages[0] and raw.name in messages[0]
    assert values == [(0, 1), (1, 1)]


def test_verify_worker_interrupt_between_files(app, tmp_path, monkeypatch):
    project = EpProject([_recording(tmp_path / f"{i}.raw") for i in range(2)])
    project.compute_checksums()
    worker = VerifyProjectRawWorker(project)
    results, hashed = [], []
    worker.finished.connect(results.append)
    worker.error.connect(results.append)

    def interrupt(path):
        hashed.append(path)
        worker.requestInterruption()
        return project.raw_checksums[str(path)]

    monkeypatch.setattr(ep_project, "_md5", interrupt)
    worker.start()
    assert worker.wait(3000)
    app.processEvents()
    assert hashed == project.raw_files[:1]
    assert not results


def test_open_entries_share_guards_and_errors(window, monkeypatch, tmp_path):
    path = tmp_path / "invalid.ep"
    path.write_bytes(b"not hdf5")
    shared = Mock(wraps=window._open_project_path)
    monkeypatch.setattr(window, "_open_project_path", shared)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    critical = Mock()
    monkeypatch.setattr(QMessageBox, "critical", critical)
    window._open_project()
    window._open_recent(str(path))
    assert shared.call_count == critical.call_count == 2
    for call in critical.call_args_list:
        message = call.args[-1]
        assert str(path) in message and message.splitlines()[1]
    file_handlers._save_recent.assert_not_called()


@pytest.mark.parametrize("cancel_folder", [True, False])
def test_relocation_cancel_keeps_current_project(window, monkeypatch, tmp_path, cancel_folder):
    path, raw = _save_snapshot(tmp_path)
    raw.unlink()
    original = path.read_bytes()
    window._current_project_path = Path("current.ep")
    folder = Mock(return_value="")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", folder)
    seen = []

    def answer():
        prompt = QApplication.activeModalWidget()
        seen.append((prompt.text(), prompt.informativeText()))
        button = prompt.defaultButton() if cancel_folder else prompt.escapeButton()
        button.click()

    QTimer.singleShot(0, answer)
    window._open_recent(str(path))
    assert len(seen) == 1 and str(raw) in seen[0][1]
    assert folder.call_count == int(cancel_folder)
    if cancel_folder:
        assert folder.call_args.args[-1] == str(path.parent)
    assert window._current_project_path == Path("current.ep")
    assert window._current_worker is None
    assert path.read_bytes() == original
    file_handlers._save_recent.assert_not_called()


@pytest.mark.parametrize("problem", ["missing", "mismatch"])
def test_failed_verification_never_merges(window, monkeypatch, tmp_path, problem):
    path, raw = _save_snapshot(tmp_path)
    if problem == "missing":
        # 模拟预检后、后台校验前磁盘断开。
        original = EpProject.find_missing_raw_files

        def disappear(project):
            missing = original(project)
            raw.unlink(missing_ok=True)
            return missing

        monkeypatch.setattr(EpProject, "find_missing_raw_files", disappear)
    else:
        raw.write_bytes(b"unrelated")
    window._current_project_path = Path("current.ep")
    critical = Mock()
    merge = Mock()
    monkeypatch.setattr(QMessageBox, "critical", critical)
    monkeypatch.setattr(file_handlers, "MergeFilesWorker", merge)
    window._open_recent(str(path))
    _wait_for(lambda: window._current_worker is None)
    assert critical.call_args.args[-1] == T(f"msg_project_raw_{problem}", n=1, files=str(raw))
    assert window._current_project_path == Path("current.ep")
    assert window.statusbar.progress.isHidden()
    merge.assert_not_called()
    file_handlers._save_recent.assert_not_called()


def test_partial_relocation_retry_lists_only_remaining_files(window, monkeypatch, tmp_path):
    paths = [tmp_path / "old" / f"leg-{i}.raw" for i in range(22)]
    path = EpProject(paths).save(tmp_path / "many.ep")
    folder = tmp_path / "moved"
    _recording(folder / paths[0].name)
    seen = []

    def answer():
        prompt = QApplication.activeModalWidget()
        seen.append((prompt.text(), prompt.informativeText().splitlines()))
        button = prompt.defaultButton() if len(seen) == 1 else prompt.escapeButton()
        button.click()

    def choose(*_):
        QTimer.singleShot(0, answer)
        return str(folder)

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", choose)
    QTimer.singleShot(0, answer)
    window._open_recent(str(path))
    assert "22" in seen[0][0] and seen[0][1] == list(map(str, paths[:20]))
    assert "21" in seen[1][0] and str(folder) in seen[1][0]
    assert seen[1][1] == list(map(str, paths[1:21]))
    assert EpProject.load(path).raw_files == paths
    assert window._current_worker is None and not window._project_dirty
    file_handlers._save_recent.assert_not_called()


def test_real_thread_retries_then_merges_only_after_exit(window, dataset, monkeypatch, tmp_path):
    path, old = _save_snapshot(tmp_path)
    original = path.read_bytes()
    moved = _recording(tmp_path / "new" / old.name)
    old.unlink()
    wrong = tmp_path / "wrong"
    choices = iter([str(wrong), str(moved.parent)])
    prompts = []

    def locate(project_path, missing, folder):
        prompts.append((project_path, missing, folder))
        return next(choices)

    monkeypatch.setattr(window, "_locate_raw_folder", locate)
    # 信号发出后保持校验线程存活，强制覆盖 isRunning() 竞态。
    release, exited = Event(), Event()

    class SlowExitVerifier(VerifyProjectRawWorker):
        def run(self):
            super().run()
            release.wait(5)
            exited.set()

    monkeypatch.setattr(file_handlers, "VerifyProjectRawWorker", SlowExitVerifier)
    opened = []

    def read_raw(raw, config):
        opened.append((raw, exited.is_set()))
        return object()

    monkeypatch.setattr(acoustic, "open_single_file", read_raw)
    monkeypatch.setattr(acoustic, "compute_sv", lambda *_: dataset)
    statuses = Mock(wraps=window.statusbar.set_status)
    monkeypatch.setattr(window.statusbar, "set_status", statuses)
    values = Mock(wraps=window.statusbar.set_progress_value)
    monkeypatch.setattr(window.statusbar, "set_progress_value", values)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    window._open_project()
    try:
        verifier = window._current_worker
        assert isinstance(verifier, SlowExitVerifier)
        _wait_for(lambda: values.call_count >= 2)
        QApplication.processEvents()
        assert window._current_worker is verifier and verifier.isRunning()
        assert not opened
        file_handlers._save_recent.assert_not_called()
    finally:
        release.set()
    _wait_for(lambda: window._current_worker is None)
    assert prompts == [(path, [old], ""), (path, [old], str(wrong))]
    assert opened == [(moved, True)]
    assert window._current_project_path == path
    assert window._current_raw_files == [moved]
    assert window._project_dirty and window._stale_results == {"integration"}
    assert window.statusbar.progress.isHidden()
    assert T("msg_project_relocated", n=1) in window.statusbar.lbl_status.text()
    assert T("msg_project_stale") in window.statusbar.lbl_status.text()
    assert path.read_bytes() == original
    file_handlers._save_recent.assert_called_once_with(str(path))
    for key in ("msg_verifying_raw", "msg_loading_file"):
        statuses.assert_any_call(T(key, cur=1, total=1, name=moved.name))
    assert values.call_count >= 4


@pytest.mark.parametrize("problem", ["partial", "channel", "mask", "inactive_mask"])
def test_open_failure_preserves_state_and_explains(
    window, dataset, tmp_path, problem
):
    project = EpProject()
    if problem == "partial":
        failure = FileFailure("bad.raw", "open_raw", "bad data", "")
        dataset = MergeResult(dataset, ("good.raw",), (failure,))
        expected = T("msg_project_partial")
    elif problem == "channel":
        project.selected_channel_id = "X"
        expected = T("msg_project_channel_missing", channel="X")
    else:
        bad_mask = np.zeros((2, 3), dtype=bool)
        if problem == "mask":
            project.noise_mask = bad_mask
        else:
            project.channel_states["B"] = {"school_mask": bad_mask}
        expected = T("msg_project_mask_mismatch")
    before = window.line_manager
    window._current_project_path = tmp_path / "current.ep"
    window.statusbar.show_progress()
    assert not window._on_project_loaded(dataset, project, tmp_path / "other.ep", relocated=1)
    assert window.line_manager is before
    assert window._current_project_path == tmp_path / "current.ep"
    assert not window._project_dirty
    assert window.statusbar.progress.isHidden()
    assert expected == window.statusbar.lbl_status.text()
    assert expected in window._message_text.toPlainText()
    if problem == "partial":
        assert "bad.raw" in window._message_text.toPlainText()
