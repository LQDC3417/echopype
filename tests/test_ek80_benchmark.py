"""验证固定窗口坐标、样本与网格对齐，以及现有输出保护。"""

import hashlib
import json

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from scripts import export_ek80_benchmark as benchmark


def test_benchmark_exports_original_samples_and_matching_grid(tmp_path, monkeypatch):
    raw = tmp_path / "input.raw"
    raw.write_bytes(b"synthetic input")
    depth = np.array([1., 2., 4., 6., 8., 10., 12., 13.])
    sv = np.full((1, 11, len(depth)), -60.)
    sv[0, :2, 1] = [np.nan, -80.]
    ds = xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"), sv),
         "Sv_corrected": (("channel", "ping_time", "range_sample"), np.full_like(sv, -10.)),
         "echo_range": ("range_sample", depth), "depth": ("range_sample", depth),
         "gain_correction": ("ping_time", np.arange(11.))},
        coords={"channel": ["A"], "range_sample": np.arange(len(depth)),
                "ping_time": np.datetime64("2025-01-01", "ns") + np.arange(11)},
    )
    ds.Sv.attrs.update(waveform_mode="CW", encode_mode="complex")
    monkeypatch.setattr(benchmark, "open_single_file", lambda *_: {
        "Sonar/Beam_group1": ds, "Platform": ds,
    })
    monkeypatch.setattr(benchmark, "compute_sv", lambda *_: ds)
    out = tmp_path / "baseline"
    benchmark.export_benchmark(raw, out)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    samples = pd.read_csv(out / "sv.csv")
    cells = pd.read_csv(out / "integration.csv")
    assert manifest["raw"]["sha256"] == hashlib.sha256(raw.read_bytes()).hexdigest()
    assert manifest["channel_id"] == "A"
    assert manifest["calibration"]["gain_correction"] == list(range(10))
    assert manifest["window"]["layer_edges_m"] == [2., 4., 6., 8., 10., 12.]
    assert manifest["window"]["interval_edges_zero_based_pings"] == [0, 5, 10]
    assert manifest["window"]["ping_times_utc"] == samples.ping_time.unique().tolist()
    assert samples.groupby("ping_index").size().tolist() == [6] * 10
    assert samples.range_sample.unique().tolist() == list(range(1, 7))
    assert samples.sv_db.isna().sum() == 1
    assert samples.sv_db.min() == -80.
    assert len(cells) == 10
    first = cells.iloc[0]
    assert (first.n_good, first.n_total, first.n_excluded) == (4, 5, 1)
    assert first.mean_Sv == pytest.approx(10 * np.log10(3e-6 / 4))
    assert first.abc == pytest.approx(1.5e-6)
    assert cells.iloc[-1].n_total == 10
    with pytest.raises(FileExistsError):
        benchmark.export_benchmark(raw, out)
