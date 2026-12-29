"""密度模块测试（保留：ABC 积分、Sv 统计摘要）"""

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from src.core.density import (
    abc_integral, calculate_abc, density_from_abc, sv_statistics_summary,
)


# ── 测试数据 ──────────────────────────────────────────────

def _make_ds_sv(n_pings=50, n_samples=100):
    """创建带 echo_range 的模拟 ds_Sv"""
    np.random.seed(42)
    Sv = np.random.uniform(-80, -40, (n_pings, n_samples))
    echo_range = np.arange(0.5, 0.5 + n_samples * 0.5, 0.5)[:n_samples]
    er_2d = np.broadcast_to(echo_range, (n_pings, n_samples)).copy()

    return xr.Dataset({
        "Sv": xr.DataArray(Sv, dims=["ping_time", "range_sample"],
                           coords={"ping_time": np.arange(n_pings), "range_sample": np.arange(n_samples)}),
        "echo_range": xr.DataArray(er_2d, dims=["ping_time", "range_sample"]),
        "ping_time": xr.DataArray(np.arange(n_pings), dims=["ping_time"]),
    })


# ── calculate_abc ─────────────────────────────────────────

def test_calculate_abc_returns_dataframe():
    """返回 DataFrame"""
    ds = _make_ds_sv()
    df = calculate_abc(ds, {})
    assert isinstance(df, pd.DataFrame)
    assert "abc" in df.columns
    assert len(df) == 50


def test_calculate_abc_positive():
    """ABC 应为正值"""
    ds = _make_ds_sv()
    df = calculate_abc(ds, {})
    assert (df["abc"] >= 0).all()


def test_abc_and_density_match_hand_calculated_backscatter():
    # 两个有效样本厚度分别为 2 m、3 m；缺测样本不贡献回波。
    abc = abc_integral(np.array([1e-4, 1e-5, np.nan]), np.array([2., 3., 4.]))
    np.testing.assert_allclose(abc, 0.00023)
    np.testing.assert_allclose(density_from_abc(abc, -30.), 2300.)
    np.testing.assert_allclose(density_from_abc(0., -30.), 0.)


def test_calculate_abc_uses_corrected_sv_without_changing_input():
    ds = xr.Dataset(
        {"Sv": (("ping_time", "range_sample"), [[-40., -50.]]),
         "Sv_corrected": (("ping_time", "range_sample"), [[-50., -60.]])},
        coords={"ping_time": [0], "echo_range": ("range_sample", [1., 3.])},
    )
    original = ds.copy(deep=True)

    np.testing.assert_allclose(calculate_abc(ds, {}).abc, [0.000022])
    xr.testing.assert_identical(ds, original)


# ── sv_statistics_summary ─────────────────────────────────

def test_sv_statistics_summary_basic():
    """基本统计"""
    ds = _make_ds_sv()
    df = sv_statistics_summary(ds)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    for col in ["mean_sv", "median_sv", "std_sv", "p5_sv", "p95_sv"]:
        assert col in df.columns


def test_abc_uses_each_ping_sample_thickness():
    ds = _make_ds_sv(n_pings=2, n_samples=3)
    ds["Sv"][:] = -40.
    ds["echo_range"][:] = [[1., 2., 3.], [1., 3., 5.]]
    values = calculate_abc(ds, {}).abc.to_numpy()
    np.testing.assert_allclose(values, 1e-4 * np.array([3., 6.]))


def test_abc_keeps_last_valid_sample_when_ping_has_nan_tail():
    ds = xr.Dataset({"Sv": (("ping_time", "range_sample"), [[-40., -40., -40., np.nan]])},
                    coords={"ping_time": [0], "echo_range": ("range_sample", [1., 2., 3., np.nan])})
    complete_grid = ds.assign_coords(echo_range=("range_sample", [1., 2., 3., 4.]))
    np.testing.assert_allclose(calculate_abc(ds, {}).abc, calculate_abc(complete_grid, {}).abc)


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_summary_linear_mean_preserves_db_distribution_and_missing_transect():
    ds = _make_ds_sv(2, 3)
    ds["Sv"][:] = [[-40., -60., np.nan], [np.nan] * 3]
    df = sv_statistics_summary(ds, np.array([0, 1]))
    cols = ["mean_sv", "median_sv", "std_sv", "min_sv", "p5_sv", "p25_sv",
            "p75_sv", "p95_sv", "max_sv"]
    np.testing.assert_allclose(df.loc[0, cols], [-42.96708622, -50, 10, -60, -59, -55, -45, -41, -40])
    assert df.loc[1, cols].isna().all()
    assert df.loc[1, "nan_ratio"] == 1
    ds["Sv"][:] = -4000.  # 线性功率下溢为零
    assert np.isnan(sv_statistics_summary(ds).loc[0, "mean_sv"])


@pytest.mark.filterwarnings("error::RuntimeWarning")
@pytest.mark.parametrize("shared_range", [True, False])
def test_abc_requires_finite_sample_and_thickness_at_same_position(shared_range):
    ds = _make_ds_sv(3, 3)
    ds["Sv"][:] = [[np.nan] * 3, [np.nan, np.nan, -40.], [-40., np.nan, -50.]]
    ds["echo_range"][:] = [1., 3., np.nan]
    if shared_range:
        ds["echo_range"] = ds.echo_range.isel(ping_time=0, drop=True)
    np.testing.assert_allclose(calculate_abc(ds, {}).abc, [np.nan, np.nan, 2e-4])
    ds["Sv"][:] = np.nan
    assert calculate_abc(ds, {}).abc.isna().all()
    ds["echo_range"][:] = np.nan
    assert calculate_abc(ds, {}).abc.isna().all()
