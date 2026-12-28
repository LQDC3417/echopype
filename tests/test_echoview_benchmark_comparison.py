import json

import numpy as np
import pandas as pd
import pytest

from scripts.compare_echoview_benchmark import _cell_report, _digest, _sample_report, main


def _sv_fixture(tmp_path):
    path = tmp_path / "selection.sv.csv"
    header = "Ping_index,Ping_date,Ping_time,Ping_milliseconds,Depth_start,Depth_stop,Range_start,Range_stop,Sample_count"
    path.write_text(header + "\n0,2025-07-06,02:40:09,694,0,0.03,0,0.03,3,-99,-50,-9.9e37\n")
    frame = pd.DataFrame({"ping_index": [0, 0], "ping_time": ["2025-07-06T02:40:09.694742Z"] * 2,
                          "range_sample": [1, 2], "echo_range_m": [.015, .025],
                          "depth_m": [.015, .025], "sv_db": [-50., np.nan]})
    return path, frame


def test_compare_sample_centres_coverage_sentinels_and_signed_delta(tmp_path):
    path, frame = _sv_fixture(tmp_path)
    assert _sample_report(frame, path)["within_screening_limits"]
    frame.loc[0, "depth_m"] = .005
    assert _sample_report(frame, path)["pings"][0]["geometry_mismatch"] == 1
    frame.loc[0, "depth_m"] = .015
    frame.loc[0, "sv_db"] = -49.98
    result = _sample_report(frame, path)
    assert not result["within_screening_limits"]
    assert result["pings"][0]["mean_signed_db"] == pytest.approx(.02)
    path.write_text(path.read_text().replace("-50,-9.9e37", "-999,-9.9e37"))
    assert _sample_report(frame, path)["pings"][0]["value_state_mismatch"] == 1
    with pytest.raises(ValueError, match="缺少 ping"):
        _sample_report(frame.assign(ping_index=1), path)
    with pytest.raises(ValueError, match="时间"):
        _sample_report(frame.assign(ping_time="2025-07-07T02:40:09.694Z"), path)


def test_compare_cells_matches_bounds_and_requires_matching_settings(tmp_path):
    path = tmp_path / "cells.csv"
    manifest = {"calibration": {"frequency_nominal": 200000., "sound_absorption": .00659667},
                "window": {"ping_index_start": 0, "ping_times_utc": [
                    f"2025-07-06T01:00:0{i}Z" for i in range(10)]},
                "effective_settings": {"integration": {"min_threshold": -70, "max_threshold": 0}}}
    raw = dict(Ping_S=[0, 5], Ping_E=[4, 9], Layer_depth_min=2, Layer_depth_max=4,
               Date_S=20250706, Date_E=20250706, Time_S=["01:00:00", "01:00:05"],
               Time_E=["01:00:04", "01:00:09"],
               Sv_mean=[-40, -999], ABC=[.0002, 0], Good_samples=[400, 401],
               Program_version="15.0.249.0", Frequency=200, Alpha=.006597,
               Minimum_Sv_threshold_applied=1, Maximum_Sv_threshold_applied=1,
               Minimum_integration_threshold=-70, Maximum_integration_threshold=0,
               Exclude_above_line_applied=0, Exclude_below_line_applied=0)
    ref = pd.DataFrame(raw)
    ref.iloc[::-1].to_csv(path, index=False)
    local = pd.DataFrame(dict(ping_start=[0, 5], ping_end=[5, 10], depth_start=2, depth_end=4,
                              mean_Sv=[-40, -999], abc=[.0002, 0], n_good=[400, 401]))
    assert _cell_report(local, path, manifest)["within_screening_limits"]
    assert not _cell_report(local.assign(n_good=400), path, manifest)["within_screening_limits"]
    assert not _cell_report(local.assign(abc=.0002), path, manifest)["within_screening_limits"]
    with pytest.raises(ValueError, match="同深度边界"):
        _cell_report(local.assign(depth_end=5), path, manifest)
    ref.assign(Date_E=20250707).to_csv(path, index=False)
    with pytest.raises(ValueError, match="端点时间"):
        _cell_report(local, path, manifest)
    ref.assign(Minimum_Sv_threshold_applied=0).to_csv(path, index=False)
    with pytest.raises(ValueError, match="条件不同"):
        _cell_report(local, path, manifest)


def test_cli_verifies_local_and_declared_raw_and_does_not_overwrite(tmp_path):
    path, local = _sv_fixture(tmp_path)
    local.to_csv(tmp_path / "sv.csv", index=False)
    raw = tmp_path / "fixture.raw"
    raw.write_bytes(b"synthetic input")
    manifest = {"raw": {"sha256": _digest(raw)}, "channel_id": "test-channel",
                "row_count": {"sv.csv": 2}, "sha256": {"sv.csv": _digest(tmp_path / "sv.csv")}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    out = tmp_path / "report.json"
    args = [str(tmp_path), "--reference-raw", str(raw), "--reference-channel", "test-channel",
            "--sv", str(path), "--out", str(out)]
    assert main(args) == 0
    result = json.loads(out.read_text())
    assert result["checks"]["sv"]["pings"][0]["compared"] == 1
    with pytest.raises(FileExistsError):
        main(args)
    raw.write_bytes(b"different input")
    with pytest.raises(SystemExit):
        main(args)
