"""鱼群识别模块测试"""

import numpy as np
import pandas as pd
import xarray as xr

from src.core.school import detect_schools, schools_to_dataframe


def test_school_mean_uses_linear_power_and_ignores_missing_samples():
    ds = _make_mock_sv()
    ds["Sv"][:] = -90.
    ds["Sv"][10:30, 20:40] = np.tile([-40., -60.], (20, 10))
    mask = detect_schools(ds, {"school_detection": {"thr": -65.}})
    assert mask.sum().item() == 400
    np.testing.assert_allclose(schools_to_dataframe(mask, ds).mean_sv, [-42.96708622])

    ds["Sv_corrected"] = xr.full_like(ds.Sv, np.nan)
    assert schools_to_dataframe(mask, ds).mean_sv.isna().all()


def _make_mock_sv(n_pings=50, n_samples=100):
    """创建模拟 Sv 数据"""
    np.random.seed(42)
    Sv = np.random.uniform(-80, -40, (n_pings, n_samples))
    # 在中间区域插入鱼群信号
    Sv[10:20, 30:50] = np.random.uniform(-55, -45, (10, 20))
    Sv[35:45, 60:80] = np.random.uniform(-55, -45, (10, 20))

    return xr.Dataset(
        {
            "Sv": xr.DataArray(
                Sv,
                dims=["ping_time", "range_sample"],
                coords={
                    "ping_time": np.arange(n_pings),
                    "range_sample": np.arange(n_samples),
                },
            ),
        }
    )


def test_detect_schools_returns_mask():
    """测试鱼群检测返回布尔 mask"""
    ds = _make_mock_sv()
    config = {
        "school_detection": {
            "method": "echoview",
            "thr": -60.0,
            "mincan": [2.0, 5.0],
            "maxlink": [2.0, 10.0],
            "minsho": [2.0, 10.0],
        }
    }
    mask = detect_schools(ds, config)
    assert mask.dtype == bool
    assert mask.dims == ("ping_time", "range_sample")


def test_schools_to_dataframe():
    """测试鱼群 mask 转 DataFrame"""
    mask = xr.DataArray(
        np.array([[True, True, False], [True, True, False], [False, False, False]]),
        dims=["ping_time", "range_sample"],
        coords={"ping_time": [0, 1, 2], "range_sample": [0, 1, 2]},
    )
    ds = xr.Dataset({
        "Sv": xr.DataArray(
            np.array([[-50, -51, -80], [-52, -53, -80], [-80, -80, -80]]),
            dims=["ping_time", "range_sample"],
            coords={"ping_time": [0, 1, 2], "range_sample": [0, 1, 2]},
        ),
    })
    df = schools_to_dataframe(mask, ds)
    assert isinstance(df, pd.DataFrame)
    assert "school_id" in df.columns
    assert "mean_sv" in df.columns
    assert len(df) > 0


def test_detect_schools_invariant_to_ping_time_precision():
    """R06: mincan/minsho horizontal units are pings, invariant to datetime64[s] vs [ns]."""
    sv = np.full((1, 15, 6), -80.0)
    sv[0, 1, 1:5] = -40.0  # 1-ping wide -> must be rejected for mincan ping=10
    sv[0, 4:14, 1:5] = -40.0  # 10-ping wide -> must be detected
    base_times = np.datetime64("2026-01-01") + np.arange(15).astype("timedelta64[s]")
    cfg = {"school_detection": {"mincan": [1.0, 10.0], "minsho": [1.0, 10.0], "maxlink": [0.0, 0.0]}}

    masks = []
    for unit in ("s", "ns"):
        ds = xr.Dataset(
            {
                "Sv": (("channel", "ping_time", "range_sample"), sv.copy()),
                "depth": ("range_sample", np.arange(6, dtype=float)),
            },
            coords={
                "channel": ["A"],
                "ping_time": base_times.astype(f"datetime64[{unit}]"),
                "range_sample": np.arange(6),
            },
        )
        masks.append(detect_schools(ds, cfg))

    np.testing.assert_array_equal(masks[0].values, masks[1].values)
    assert int(masks[0].values[1].sum()) == 0
    assert int(masks[0].values[4:14, 1:5].sum()) == 40


def test_detect_schools_does_not_mutate_sv_on_descending_depth():
    """Invariant #1: descending vertical coordinates must never mutate input Sv in place."""
    sv = np.full((1, 6, 8), -80.0)
    sv[0, 1:5, 1:4] = -40.0
    original = sv.copy()
    ds = xr.Dataset(
        {
            "Sv": (("channel", "ping_time", "range_sample"), sv),
            "depth": ("range_sample", np.arange(8, dtype=float)[::-1]),
        },
        coords={"channel": ["A"], "ping_time": np.arange(6), "range_sample": np.arange(8)},
    )
    cfg = {"school_detection": {"mincan": [1.0, 2.0], "minsho": [1.0, 2.0], "maxlink": [0.0, 0.0]}}

    mask = detect_schools(ds, cfg)
    np.testing.assert_array_equal(ds["Sv"].values, original)
    assert int(mask.values[1:5, 1:4].sum()) == 12
    assert int(mask.values[:, 4:].sum()) == 0
