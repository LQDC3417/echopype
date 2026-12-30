
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from src.core.export import export_sv_to_csv, export_to_excel, export_to_netcdf, export_to_zarr
from src.gui.handlers import interaction_handlers
from src.gui.handlers.interaction_handlers import InteractionMixin


def test_export_preserves_channels_and_navigation(tmp_path):
    dataset = xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"), np.array([[[-50.0]], [[-60.0]]])),
         "latitude": ("ping_time", [30.0]), "longitude": ("ping_time", [120.0])},
        coords={"channel": ["38k", "120k"], "ping_time": [np.datetime64("2026-01-01", "ns")], "range_sample": [0]},
    )
    output = export_sv_to_csv(dataset, tmp_path / "sv.csv")
    frame = pd.read_csv(output)
    assert frame["channel"].tolist() == ["38k", "120k"]
    assert frame["Sv"].tolist() == [-50.0, -60.0]
    output = export_to_netcdf(dataset, tmp_path / "sv.nc")
    with xr.open_dataset(output, engine="h5netcdf") as restored:
        xr.testing.assert_equal(restored, dataset)


def test_netcdf_omits_optional_none_attributes_without_mutating_source(tmp_path):
    dataset = xr.Dataset({"Sv_corrected": ("sample", [-50.])}, attrs={"optional": None})
    dataset.Sv_corrected.attrs = {"noise_max": None, "units": "dB"}
    output = export_to_netcdf(dataset, tmp_path / "clean.nc")
    with xr.open_dataset(output, engine="h5netcdf") as restored:
        assert restored.Sv_corrected.attrs == {"units": "dB"}
        assert "optional" not in restored.attrs
    assert dataset.Sv_corrected.attrs["noise_max"] is None
    assert dataset.attrs["optional"] is None


def test_excel_without_results_contains_explanation(tmp_path):
    output = export_to_excel(None, pd.DataFrame(), tmp_path / "results.xlsx")
    assert pd.ExcelFile(output).sheet_names == ["说明"]
    assert pd.read_excel(output, sheet_name="说明")["说明"].tolist() == [
        "当前没有鱼群或积分结果"
    ]


def test_zarr_roundtrip(tmp_path):
    dataset = xr.Dataset({"Sv": ("sample", [-50.0])})
    output = export_to_zarr(dataset, tmp_path / "sv_data.zarr")
    with xr.open_zarr(output, consolidated=False) as restored:
        xr.testing.assert_equal(restored, dataset)


def test_zarr_default_preserves_existing_directory(tmp_path):
    output = tmp_path / "sv_data.zarr"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError):
        export_to_zarr(xr.Dataset({"Sv": ("sample", [-50.0])}), output)

    assert marker.read_text(encoding="utf-8") == "keep"


def test_gui_zarr_only_exports_selected_sv(monkeypatch, tmp_path):
    dataset = xr.Dataset({"Sv": ("sample", [-50.0])})

    class Dialog:
        Accepted = 1

        def __init__(self, _parent):
            pass

        def exec(self):
            return self.Accepted

        def get_formats(self):
            return ["zarr"]

        def get_content(self):
            return {"sv": True, "schools": False, "grid": False}

    calls = []
    monkeypatch.setattr(interaction_handlers, "ExportDialog", Dialog)
    monkeypatch.setattr(
        "src.core.export.export_to_zarr",
        lambda ds, path: calls.append((ds, path)) or path,
    )
    host = type("Host", (), {})()
    host._config = {"output": {"dir": str(tmp_path)}}
    host._ds_Sv = dataset
    host._get_analysis_ds = lambda: dataset
    host._schools_df = None
    host._integration_df = None
    host._input_incomplete = False
    host.statusbar = type("StatusBar", (), {"set_status": lambda self, text: calls.append(text)})()

    InteractionMixin._export(host)

    assert calls[0] == (dataset, tmp_path / "sv_data.zarr")
    assert "1" in calls[1]


def test_gui_existing_zarr_reports_error_before_other_exports(monkeypatch, tmp_path):
    dataset = xr.Dataset({"Sv": ("sample", [-50.0])})
    existing = tmp_path / "sv_data.zarr"
    existing.mkdir()
    marker = existing / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    class Dialog:
        Accepted = 1

        def __init__(self, _parent):
            pass

        def exec(self):
            return self.Accepted

        def get_formats(self):
            return ["zarr", "netcdf"]

        def get_content(self):
            return {"sv": True, "schools": False, "grid": False}

    messages = []
    monkeypatch.setattr(interaction_handlers, "ExportDialog", Dialog)
    monkeypatch.setattr(interaction_handlers.QMessageBox, "warning",
                        lambda _parent, _title, message: messages.append(message))
    host = type("Host", (), {})()
    host._config = {"output": {"dir": str(tmp_path)}}
    host._ds_Sv = dataset
    host._get_analysis_ds = lambda: dataset
    host._schools_df = None
    host._integration_df = None
    host._input_incomplete = False
    host.statusbar = type("StatusBar", (), {"set_status": lambda self, text: messages.append(text)})()

    InteractionMixin._export(host)

    assert len(messages) == 1
    assert "sv_data.zarr" in messages[0]
    assert marker.read_text(encoding="utf-8") == "keep"
    assert not (tmp_path / "sv_data.nc").exists()


def test_gui_export_conflict_cancel_writes_nothing(monkeypatch, tmp_path):
    dataset = xr.Dataset({"Sv": ("sample", [-50.0])})
    existing = tmp_path / "sv_data.nc"
    existing.write_text("keep", encoding="utf-8")

    class Dialog:
        Accepted = 1

        def __init__(self, _parent):
            pass

        def exec(self):
            return self.Accepted

        def get_formats(self):
            return ["netcdf"]

        def get_content(self):
            return {"sv": True, "schools": False, "grid": False}

    calls = []
    monkeypatch.setattr(interaction_handlers, "ExportDialog", Dialog)
    monkeypatch.setattr(
        interaction_handlers.QMessageBox,
        "question",
        lambda *_args, **_kwargs: interaction_handlers.QMessageBox.No,
    )
    monkeypatch.setattr(
        "src.core.export.export_to_netcdf",
        lambda *_args, **_kwargs: calls.append("write"),
    )
    host = type("Host", (), {})()
    host._config = {"output": {"dir": str(tmp_path)}}
    host._ds_Sv = dataset
    host._get_analysis_ds = lambda: dataset
    host._schools_df = None
    host._integration_df = None
    host._input_incomplete = False
    host._ensure_result_exportable = lambda *_names: True
    host.statusbar = type("StatusBar", (), {"set_status": lambda self, text: calls.append(text)})()

    InteractionMixin._export(host)

    assert calls == ["导出已取消，未写入文件"]
    assert existing.read_text(encoding="utf-8") == "keep"


def test_netcdf_failed_overwrite_preserves_existing_file(tmp_path):
    """R03: failed netCDF overwrite must keep previous valid file and leave no temp files."""
    nc_path = tmp_path / "overwrite.nc"
    dataset = xr.Dataset({"Sv": (("ping_time", "range_sample"), [[-50.0, -51.0]])})
    export_to_netcdf(dataset, nc_path)
    original_bytes = nc_path.read_bytes()

    broken = dataset.copy()
    broken.attrs["flag"] = True  # h5netcdf rejects bool attrs
    with pytest.raises(Exception):
        export_to_netcdf(broken, nc_path)

    assert nc_path.read_bytes() == original_bytes
    assert not list(tmp_path.glob("*.tmp*"))


def test_zarr_failed_overwrite_preserves_existing_directory(tmp_path, monkeypatch):
    """R03: failed Zarr overwrite must keep previous valid directory untouched."""
    zarr_dir = tmp_path / "sv_data.zarr"
    export_to_zarr(xr.Dataset({"Sv": ("sample", [-50.0])}), zarr_dir)
    marker = zarr_dir / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    def boom(self, target, *args, **kwargs):
        Path(target).mkdir(parents=True, exist_ok=True)
        raise RuntimeError("simulated zarr write failure")

    monkeypatch.setattr(xr.Dataset, "to_zarr", boom)
    with pytest.raises(RuntimeError, match="simulated zarr write failure"):
        export_to_zarr(xr.Dataset({"Sv": ("sample", [-60.0])}), zarr_dir, overwrite=True)

    assert marker.read_text(encoding="utf-8") == "keep"
    assert not list(tmp_path.glob("*.tmp"))
    assert not list(tmp_path.glob("*.bak"))


def test_gui_export_failure_reports_error_and_preserves_old_file(monkeypatch, tmp_path):
    """R03: GUI export catches write failure, shows error dialog, and avoids success status."""
    existing = tmp_path / "sv_data.nc"
    dataset = xr.Dataset({"Sv": (("ping_time", "range_sample"), [[-50.0]])})
    export_to_netcdf(dataset, existing)
    original_bytes = existing.read_bytes()

    broken = dataset.copy()
    broken.attrs["flag"] = True

    class Dialog:
        Accepted = 1

        def __init__(self, _parent):
            pass

        def exec(self):
            return self.Accepted

        def get_formats(self):
            return ["netcdf"]

        def get_content(self):
            return {"sv": True, "schools": False, "grid": False}

    errors = []
    statuses = []
    monkeypatch.setattr(interaction_handlers, "ExportDialog", Dialog)
    monkeypatch.setattr(
        interaction_handlers.QMessageBox,
        "question",
        lambda *_args, **_kwargs: interaction_handlers.QMessageBox.Yes,
    )
    monkeypatch.setattr(
        interaction_handlers.QMessageBox,
        "critical",
        lambda _parent, _title, msg: errors.append(msg),
    )

    host = type("Host", (), {})()
    host._config = {"output": {"dir": str(tmp_path)}}
    host._ds_Sv = broken
    host._get_analysis_ds = lambda: broken
    host._schools_df = None
    host._integration_df = None
    host._input_incomplete = False
    host._ensure_result_exportable = lambda *_names: True
    host._append_error_message = lambda msg: errors.append(msg)
    host.statusbar = type("StatusBar", (), {"set_status": lambda self, text: statuses.append(text)})()

    InteractionMixin._export(host)

    assert len(errors) == 2
    assert "sv_data.nc" in errors[0]
    assert statuses and "导出完成" not in statuses[-1]
    assert existing.read_bytes() == original_bytes


def test_real_sed_csv_and_excel_roundtrip_and_atomic_failure(tmp_path, monkeypatch):
    from src.core.export import export_real_sed_to_csv

    targets = pd.DataFrame({"target_id": [1, 2], "ts_db": [-42.5, -39.0], "depth_m": [12.0, 18.5]})
    grid = pd.DataFrame({"interval": [0], "n_targets": [2], "mean_ts_db": [-40.4]})

    csv_path = export_real_sed_to_csv(targets, tmp_path / "sed_targets.csv")
    pd.testing.assert_frame_equal(pd.read_csv(csv_path), targets)

    original = csv_path.read_bytes()

    def boom(self, *_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_csv", boom)
    with pytest.raises(OSError, match="disk full"):
        export_real_sed_to_csv(targets, csv_path)
    assert csv_path.read_bytes() == original

    xlsx = export_to_excel(
        None,
        None,
        tmp_path / "results.xlsx",
        sed_targets_df=targets,
        sed_grid_df=grid,
    )
    assert pd.ExcelFile(xlsx).sheet_names == ["单体目标", "SED网格"]
    pd.testing.assert_frame_equal(pd.read_excel(xlsx, sheet_name="单体目标"), targets)
    pd.testing.assert_frame_equal(pd.read_excel(xlsx, sheet_name="SED网格"), grid)


def test_export_dialog_and_handler_support_real_sed_and_stale_guard(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from src.gui.export_dialog import ExportDialog

    QApplication.instance() or QApplication([])
    dlg = ExportDialog()
    assert dlg.get_content()["real_sed"] is False
    dlg.chk_real_sed.setChecked(True)
    assert dlg.get_content()["real_sed"] is True

    targets = pd.DataFrame({"target_id": [1], "ts_db": [-41.0]})
    grid = pd.DataFrame({"interval": [0], "n_targets": [1]})

    class _Dialog:
        Accepted = 1

        def __init__(self, _parent):
            pass

        def exec(self):
            return self.Accepted

        def get_formats(self):
            return ["csv", "excel"]

        def get_content(self):
            return {"sv": False, "schools": False, "grid": False, "real_sed": True}

    monkeypatch.setattr(interaction_handlers, "ExportDialog", _Dialog)
    statuses = []
    checked = []

    host = type("Host", (), {})()
    host._config = {"output": {"dir": str(tmp_path)}}
    host._ds_Sv = None
    host._schools_df = None
    host._integration_df = None
    host._real_sed_df = targets
    host._real_sed_grid_df = grid
    host._input_incomplete = False
    host._ensure_result_exportable = lambda *names: checked.append(names) or False
    host.statusbar = type("StatusBar", (), {"set_status": lambda self, text: statuses.append(text)})()

    # Stale guard blocks export when _ensure_result_exportable returns False.
    InteractionMixin._export(host)
    assert checked == [("real_sed",)]
    assert not (tmp_path / "sed_targets.csv").exists()
    assert not (tmp_path / "sed_grid.csv").exists()
    assert not (tmp_path / "results.xlsx").exists()

    # Fresh export writes both CSVs and Excel sheets.
    host._ensure_result_exportable = lambda *_names: True
    InteractionMixin._export(host)
    assert (tmp_path / "sed_targets.csv").exists()
    assert (tmp_path / "sed_grid.csv").exists()
    assert pd.ExcelFile(tmp_path / "results.xlsx").sheet_names == ["单体目标", "SED网格"]
    assert statuses and "导出完成" in statuses[-1]

    # Overwrite prompt lists sed_targets.csv & sed_grid.csv and cancel leaves files untouched.
    prompts = []
    old_targets = (tmp_path / "sed_targets.csv").read_bytes()
    monkeypatch.setattr(
        interaction_handlers.QMessageBox,
        "question",
        lambda _parent, _title, text, *_args: prompts.append(text) or interaction_handlers.QMessageBox.No,
    )
    InteractionMixin._export(host)
    assert prompts and "sed_targets.csv" in prompts[0] and "sed_grid.csv" in prompts[0]
    assert (tmp_path / "sed_targets.csv").read_bytes() == old_targets
