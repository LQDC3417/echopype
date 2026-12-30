"""多频比较不应将缺测 ping 视为零散射。"""

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from src.core.multifreq import compare_frequencies


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_missing_pings_do_not_change_channel_abc_statistics():
    sv = np.full((2, 4, 2), np.nan)
    sv[0, 0] = -40.
    sv[0, 1] = -50.
    ds = xr.Dataset(
        {"Sv": (("channel", "ping_time", "range_sample"), sv)},
        coords={"channel": ["A", "B"], "ping_time": np.arange(4),
                "echo_range": ("range_sample", [1., 2.])},
    )
    result = compare_frequencies(ds, {})
    pd.testing.assert_frame_equal(result, compare_frequencies(ds.isel(ping_time=slice(2)), {}))
    assert result.loc[0, "mean_abc"] == pytest.approx(1.1e-4)
    assert result.loc[1, ["mean_abc", "std_abc", "max_abc"]].isna().all()
