import numpy as np
import pandas as pd
import pytest
import xarray as xr

from src.core import sed


@pytest.mark.parametrize("raw_files", [["a.raw"], ["a.raw", "b.raw"]])
def test_gui_sed_workers_use_active_surface_and_layer_width(raw_files):
    from unittest.mock import Mock

    from src.gui.handlers.analysis_handlers import AnalysisMixin

    host = Mock()
    host._ds_Sv = xr.Dataset({"depth": ("range_sample", [0., 7., 15.]),
                              "bottom_depth": ("ping_time", [12.]),
                              "Sv": (("ping_time", "range_sample"), [[-50.] * 3])},
                             coords={"ping_time": [0]})
    host._current_raw_files = raw_files
    host._surface_depth_m = 2.
    host._config = {"surface_line": {"depth_m": 1.}, "integration": {"layer_width": 3.}}
    host.property_panel.processing.get_integration_config.return_value = {"layer_width": 5.}
    host.property_panel.processing.get_real_sed_config.return_value = {}
    host._get_sed_region_boundaries.return_value = (None, None)
    AnalysisMixin._run_real_sed(host)
    worker = host._start_worker.call_args.args[0]
    targets = pd.DataFrame({"ping_idx": [0] * 4, "range_m": [1., 2., 7., 12.], "ts_db": [-50.] * 4})
    grid = sed.aggregate_targets_to_grid(targets, worker.ds_Sv, worker.config)
    assert grid.depth_start.tolist() == [2., 7.]
    assert grid.depth_end.tolist() == [7., 12.]
    assert grid.n_targets.tolist() == [1, 2]


def test_pldl_width_includes_shoulders_below_detection_threshold():
    ts = np.array([-61., -56., -55., -50., -54., -56., -57.])
    candidates = sed._detect_ping_candidates(ts, -53., 6., 5., 0.9, 1.1)
    assert candidates == [dict(peak_idx=3, peak_ts=-50., left=1, right=5,
                               pulse_len=5, norm_pulse=1.)]
    assert not sed._detect_ping_candidates(ts, -53., 6., 1., 0.9, 1.1)


@pytest.mark.parametrize("gap", [np.nan, np.inf, -np.inf])
def test_pldl_stops_at_nonfinite_samples_and_array_edges(gap):
    ts = np.array([-55., -50., -54., gap, -55., -50., -56.])
    candidates = sed._detect_ping_candidates(ts, -53., 6., 3., 1., 1.)
    assert [(c["left"], c["right"]) for c in candidates] == [(0, 2), (4, 6)]


def test_distinct_threshold_peaks_can_share_a_pldl_window():
    ts = np.array([-50., -54., -51.])
    candidates = sed._detect_ping_candidates(ts, -53., 6., 3., 1., 1.)
    assert [c["peak_idx"] for c in candidates] == [0, 2]


def test_real_sed_preserves_nonzero_echo_range_origin(monkeypatch):
    beam_group = xr.Dataset(
        {
            "backscatter_r": (("ping_time", "range_sample", "beam"), np.ones((1, 3, 4))),
            "backscatter_i": (("ping_time", "range_sample", "beam"), np.zeros((1, 3, 4))),
        }
    )
    echodata = {"Sonar/Beam_group1": beam_group}
    ds_ts = xr.Dataset(
        {"TS": (("ping_time", "range_sample"), [[-80.0, -40.0, -80.0]])},
        coords={"echo_range": ("range_sample", [10.0, 11.0, 12.0])},
    )
    monkeypatch.setattr(
        sed,
        "_detect_ping_candidates",
        lambda *_args: [{"peak_idx": 1, "left": 0, "right": 2, "peak_ts": -40.0, "pulse_len": 3, "norm_pulse": 1.0}],
    )
    monkeypatch.setattr(
        sed,
        "compute_split_beam_angles",
        lambda window, *_args: (np.zeros(len(window)), np.zeros(len(window))),
    )

    result = sed.detect_single_targets_real(echodata, ds_ts, {})

    assert result.loc[0, "range_m"] == pytest.approx(11.0)

    assert result.loc[0, ["sample_start", "sample_idx", "sample_end"]].tolist() == [0, 1, 2]
    assert (result.pulse_len == result.sample_end - result.sample_start + 1).all()
    empty = sed.detect_single_targets_real(
        echodata, ds_ts, {"single_target_real": {"min_depth_m": 30}}
    )
    assert empty.empty and {"sample_start", "sample_end"} <= set(empty.columns)

    ds_ts["depth"] = ds_ts.echo_range + 5
    result = sed.detect_single_targets_real(
        echodata, ds_ts, {"single_target_real": {"min_depth_m": 15}}
    )
    assert len(result) == 1
    assert result.loc[0, "range_m"] == pytest.approx(11.0)
    assert result.loc[0, "depth_m"] == pytest.approx(16.0)
    assert len(sed.filter_targets_by_region(result, np.array([15.]), np.array([17.]))) == 1


def test_real_sed_selects_one_channel_without_leaking_channel_dimension(monkeypatch):
    channels = ["38kHz", "120kHz"]
    echodata = {"Sonar/Beam_group1": xr.Dataset(
        {"backscatter_r": (("channel", "ping_time", "range_sample", "beam"),
                           np.ones((2, 1, 3, 4))),
         "backscatter_i": (("channel", "ping_time", "range_sample", "beam"),
                           np.zeros((2, 1, 3, 4)))},
        coords={"channel": channels},
    )}
    ds_ts = xr.Dataset(
        {"TS": (("channel", "ping_time", "range_sample"),
                [[[-80., -40., -80.]], [[-80., -35., -80.]]]),
         "echo_range": (("channel", "range_sample"), [[10., 11., 12.], [20., 21., 22.]]),
         "depth": (("channel", "range_sample"), [[15., 16., 17.], [25., 26., 27.]])},
        coords={"channel": channels},
    )
    monkeypatch.setattr(sed, "_detect_ping_candidates", lambda *_args: [
        {"peak_idx": 1, "left": 0, "right": 2, "peak_ts": -35.,
         "pulse_len": 3, "norm_pulse": 1.},
    ])
    monkeypatch.setattr(sed, "compute_split_beam_angles", lambda window, *_args: (
        np.zeros(len(window)), np.zeros(len(window)),
    ))

    result = sed.detect_single_targets_real(echodata, ds_ts, {}, channel_id="120kHz")

    assert len(result) == 1
    assert result.loc[0, "channel"] == "120kHz"
    assert result.loc[0, "range_m"] == pytest.approx(21.)
    assert result.loc[0, "depth_m"] == pytest.approx(26.)
