"""增强底部检测模块测试"""

import numpy as np
import pytest
import xarray as xr

from src.core.bottom_detection import (
    detect_bottom,
    detect_bottom_afsc,
    detect_bottom_enhanced,
    validate_bottom_line,
    _smooth_ping,
    _find_echo_envelope,
)


def _bottom_ds(sv, depth=None, corrected=None):
    sv = np.asarray(sv, dtype=float)
    if sv.ndim == 1:
        sv = sv[None, :]
    n_pings, n_samples = sv.shape
    coords = np.tile(np.arange(n_samples, dtype=float), (n_pings, 1)) if depth is None else np.asarray(depth)
    variables = {"Sv": (("ping_time", "range_sample"), sv),
                 "depth": (("ping_time", "range_sample"), coords)}
    if corrected is not None:
        variables["Sv_corrected"] = (("ping_time", "range_sample"), np.asarray(corrected, dtype=float))
    return xr.Dataset(variables, coords={"ping_time": np.arange(n_pings), "range_sample": np.arange(n_samples)})


@pytest.fixture
def mock_ds_Sv():
    """创建模拟的 Sv 数据集（带底部回波）"""
    np.random.seed(42)
    n_pings = 200
    n_samples = 400

    depth_2d = np.tile(np.linspace(0, 40, n_samples), (n_pings, 1))

    # 模拟有底部回波的 Sv 数据（底部约在 25m 处）
    Sv = np.random.uniform(-70, -40, (n_pings, n_samples))
    for i in range(n_pings):
        bottom_idx = 250 + np.random.randint(-5, 5)  # 底部在 250 号样本附近
        Sv[i, bottom_idx:] = -5 + np.random.uniform(-3, 3, n_samples - bottom_idx)

    return xr.Dataset({
        'Sv': xr.DataArray(Sv, dims=['ping_time', 'range_sample']),
        'depth': xr.DataArray(depth_2d, dims=['ping_time', 'range_sample']),
    }, coords={
        'ping_time': np.arange(n_pings),
        'range_sample': np.arange(n_samples),
    })


@pytest.fixture
def mock_bottom():
    """创建模拟的底部深度数组"""
    np.random.seed(42)
    bottom = np.random.uniform(20, 30, 100)
    # 插入异常跳变
    bottom[50] = 80
    bottom[75] = 5
    return bottom


class TestSmoothPing:
    """_smooth_ping 函数测试"""

    def test_smoothing(self):
        """测试平滑效果"""
        ping = np.random.randn(100) * 5 - 50
        smoothed = _smooth_ping(ping, window_len=11)

        assert smoothed.shape == ping.shape
        assert np.std(smoothed) < np.std(ping)

    def test_with_nan(self):
        """测试处理 NaN"""
        ping = np.random.randn(100) * 5 - 50
        ping[50:60] = np.nan
        smoothed = _smooth_ping(ping, window_len=11)

        assert smoothed.shape == ping.shape
        assert np.any(np.isnan(smoothed))

    def test_all_nan(self):
        """测试全 NaN"""
        ping = np.full(100, np.nan)
        smoothed = _smooth_ping(ping, window_len=11)

        assert smoothed.shape == ping.shape
        assert np.all(np.isnan(smoothed))


class TestFindEchoEnvelope:
    """_find_echo_envelope 函数测试"""

    def test_simple_envelope(self):
        """测试简单 echo envelope"""
        ping = np.zeros(100)
        ping[30:50] = np.array([
            10, 20, 30, 40, 50, 45, 40, 35, 30, 25,
            20, 15, 10, 5, 0, -5, -10, -15, -20, -25
        ])

        result = _find_echo_envelope(ping, peak_idx=35, threshold=20, search_min_idx=5)
        assert result is not None
        assert 30 < result < 40

    def test_no_envelope(self):
        """测试无 envelope"""
        ping = np.zeros(100)
        result = _find_echo_envelope(ping, peak_idx=50, threshold=20, search_min_idx=10)
        assert result is None


class TestValidateBottomLine:
    """validate_bottom_line 函数测试"""

    def test_detect_anomalies(self, mock_bottom):
        """测试检测异常跳变"""
        validated, relevance = validate_bottom_line(mock_bottom, validation_window=15, validation_threshold=3.0)

        assert validated.shape == mock_bottom.shape
        assert relevance.shape == mock_bottom.shape
        assert np.sum(relevance == 0) > 0  # 应该检测到异常

    def test_no_anomalies(self):
        """测试无异常情况"""
        bottom = np.linspace(20, 30, 100)  # 平滑的底部
        validated, relevance = validate_bottom_line(bottom, validation_window=15, validation_threshold=3.0)

        assert np.sum(relevance == 0) == 0  # 不应该有异常


class TestDetectBottomEnhanced:
    """detect_bottom_enhanced 函数测试"""

    def test_basic_enhanced(self, mock_ds_Sv):
        """测试增强底部检测"""
        bottom = detect_bottom_enhanced(
            mock_ds_Sv,
            peak_threshold=-25.0,
            discrimination_threshold=-35.0,
        )

        assert bottom.shape == (200,)
        n_valid = np.sum(np.isfinite(bottom))
        assert n_valid > 0
        assert np.nanmin(bottom) > 0
        assert np.nanmax(bottom) < 40

    def test_with_validation(self, mock_ds_Sv):
        """测试带验证的检测"""
        bottom = detect_bottom_enhanced(
            mock_ds_Sv,
            peak_threshold=-25.0,
            discrimination_threshold=-35.0,
            validation_window=10,
            validation_threshold=2.0,
        )

        n_valid = np.sum(np.isfinite(bottom))
        assert n_valid > 0


class TestDetectBottomAfsc:
    """detect_bottom_afsc 函数测试"""

    def test_basic_afsc(self, mock_ds_Sv):
        """测试 AFSC 底部检测"""
        bottom = detect_bottom_afsc(
            mock_ds_Sv,
            search_min=5.0,
            window_len=11,
            backstep=25.0,
        )

        assert bottom.shape == (200,)
        n_valid = np.sum(np.isfinite(bottom))
        assert n_valid > 0

    def test_custom_params(self, mock_ds_Sv):
        """测试自定义参数"""
        bottom = detect_bottom_afsc(
            mock_ds_Sv,
            search_min=10.0,
            window_len=15,
            backstep=30.0,
        )

        n_valid = np.sum(np.isfinite(bottom))
        assert n_valid > 0


class TestDetectBottom:
    """detect_bottom 统一接口测试"""

    def test_enhanced_method(self, mock_ds_Sv):
        """测试 enhanced 方法"""
        bottom = detect_bottom(mock_ds_Sv, method='enhanced',
                              peak_threshold=-25.0, discrimination_threshold=-35.0)
        assert bottom.shape == (200,)

    def test_afsc_method(self, mock_ds_Sv):
        """测试 afsc 方法"""
        bottom = detect_bottom(mock_ds_Sv, method='afsc',
                              search_min=5.0, backstep=25.0)
        assert bottom.shape == (200,)

    def test_invalid_method(self, mock_ds_Sv):
        """测试无效方法"""
        with pytest.raises(ValueError, match="不支持的底部检测方法"):
            detect_bottom(mock_ds_Sv, method='invalid')


if __name__ == '__main__':
    pytest.main([__file__, '-v'])


class TestBottomDetectionFixes:
    """R02 / A01 / R08 regression tests."""

    def test_offset_m_subtracts_consistently_across_all_methods(self):
        from src.core.bottom_detection import detect_bottom_basic

        sv = np.full((1, 3, 100), -80.0)
        sv[0, :, 50:60] = -30.0
        er = np.broadcast_to(np.arange(100, dtype=float), (1, 3, 100)).copy()
        ds = xr.Dataset(
            {
                "Sv": (("channel", "ping_time", "range_sample"), sv),
                "echo_range": (("channel", "ping_time", "range_sample"), er),
                "depth": (("channel", "ping_time", "range_sample"), er),
            },
            coords={
                "channel": ["A"],
                "ping_time": np.datetime64("2026-01-01") + np.arange(3).astype("timedelta64[s]"),
                "range_sample": np.arange(100),
            },
        )
        for name, fn, kwargs in (
            ("basic", detect_bottom_basic, {"threshold": -35.0, "bin_skip_from_surface": 5}),
            ("enhanced", detect_bottom_enhanced, {"smoothing_window": 1}),
            ("afsc", detect_bottom_afsc, {"search_min": 5.0, "window_len": 1}),
        ):
            b0 = fn(ds, offset_m=0.0, **kwargs)
            b2 = fn(ds, offset_m=2.0, **kwargs)
            assert np.all(np.isfinite(b0)) and np.all(np.isfinite(b2)), name
            np.testing.assert_allclose(b0 - b2, 2.0, err_msg=f"{name} offset_m sign")
            assert np.all(b2 < 50.0), f"{name} should lift bottom above 50m echo"

    def test_enhanced_masks_rejected_outlier_as_nan(self):
        sv = np.full((1, 4, 110), -80.0)
        sv[0, 0:3, 10:15] = -20.0
        sv[0, 3, 90:95] = -20.0
        er = np.broadcast_to(np.arange(110, dtype=float), (1, 4, 110)).copy()
        ds = xr.Dataset(
            {
                "Sv": (("channel", "ping_time", "range_sample"), sv),
                "echo_range": (("channel", "ping_time", "range_sample"), er),
                "depth": (("channel", "ping_time", "range_sample"), er),
            },
            coords={"channel": ["A"], "ping_time": np.arange(4), "range_sample": np.arange(110)},
        )
        bottom = detect_bottom_enhanced(ds, smoothing_window=1, offset_m=0.0, validation_threshold=3.0)
        np.testing.assert_allclose(bottom, [9.0, 9.0, 9.0, np.nan], equal_nan=True)

    def test_all_methods_use_per_ping_2d_depth_and_ignore_short_ping0(self):
        from src.core.bottom_detection import detect_bottom_basic

        sv = np.full((1, 2, 20), -80.0)
        sv[0, 0, 10:14] = -20.0
        sv[0, 1, 10:14] = -20.0
        depth = np.array(
            [
                np.concatenate([np.arange(12, dtype=float), np.full(8, np.nan)]),
                np.arange(20, dtype=float) * 2.0,
            ]
        )[None]
        ds = xr.Dataset(
            {
                "Sv": (("channel", "ping_time", "range_sample"), sv),
                "echo_range": (("channel", "ping_time", "range_sample"), depth),
                "depth": (("channel", "ping_time", "range_sample"), depth),
            },
            coords={"channel": ["A"], "ping_time": np.arange(2), "range_sample": np.arange(20)},
        )
        # basic: scalar threshold -25 means (-25, -15) dB; first hit at sample 10 -> ping0=10m, ping1=20m
        np.testing.assert_allclose(
            detect_bottom_basic(ds, threshold=-25.0, offset_m=0.0, bin_skip_from_surface=2),
            [10.0, 20.0],
        )
        # enhanced: sample 9 -> ping0=9m, ping1=18m
        np.testing.assert_allclose(
            detect_bottom_enhanced(ds, smoothing_window=1, offset_m=0.0),
            [9.0, 18.0],
        )
        # afsc: near edge at sample 10 -> ping1 depth is 20m (not ping0's 10m)
        afsc_b = detect_bottom_afsc(ds, search_min=5.0, window_len=1, offset_m=0.0)
        assert afsc_b[0] < 12.0
        assert afsc_b[1] > 18.0


@pytest.mark.parametrize("method", ["enhanced", "afsc"])
def test_second_echo_suppression_and_weak_midwater(method):
    sv = np.full((5, 140), -80.0)
    sv[:, 24:29] = -30.0
    sv[:, 50:62] = -5.0  # 真底部
    sv[:, 99:112] = 0.0  # 强二次回波，约为真底深度的两倍
    if method == "enhanced":
        def detect(data, **kw):
            return detect_bottom_enhanced(data, smoothing_window=1, **kw)
        opts = {"peak_threshold": -20.0, "discrimination_threshold": -40.0}
    else:
        def detect(data, **kw):
            return detect_bottom_afsc(data, window_len=1, **kw)
        opts = {"peak_threshold": -20.0, "backstep": 15.0}
    result = detect(_bottom_ds(sv), offset_m=0.0, **opts)
    assert np.nanmedian(result) < 70.0

    weak = np.full((5, 140), -80.0)
    weak[:, 24:29] = -55.0  # 低于 peak_threshold，不应压制真深底
    weak[:, 99:112] = -5.0
    if method == "enhanced":
        result = detect(_bottom_ds(weak), offset_m=0.0, **opts)
    else:
        result = detect(_bottom_ds(weak), offset_m=0.0, **opts)
    assert np.nanmedian(result) > 90.0


@pytest.mark.parametrize("method", ["enhanced", "afsc"])
def test_second_echo_suppression_does_not_cascade_to_weak_half_depth_spikes(method):
    sv = np.full((6, 80), -80.0)
    sv[:, 12] = -40.0
    sv[:, 26] = -39.0
    sv[:, 49:56] = -13.0
    ds = _bottom_ds(sv)
    if method == "enhanced":
        result = detect_bottom_enhanced(
            ds, smoothing_window=1, peak_threshold=-40.0,
            discrimination_threshold=-50.0, second_echo_suppression=True,
            max_slope_m_per_ping=2.0, offset_m=0.0,
        )
    else:
        result = detect_bottom_afsc(
            ds, window_len=1, peak_threshold=-40.0,
            second_echo_suppression=True, max_slope_m_per_ping=2.0,
            offset_m=0.0,
        )
    assert np.all(np.isfinite(result))
    assert 48.0 <= np.median(result) <= 52.0


def test_validate_line_keeps_steep_slope_and_masks_isolated_spike_and_ping_zero():
    from src.core.bottom_detection import _validate_line

    steep = np.linspace(10.0, 35.0, 20)
    np.testing.assert_allclose(_validate_line(steep, 2.0, 15, 3.0, 10), steep)
    anomaly = np.array([20.0, 20.1, 19.9, 45.0, 20.0, 20.2])
    filtered = _validate_line(anomaly, 2.0, 15, 3.0, 10)
    assert np.isnan(filtered[3])
    np.testing.assert_allclose(filtered[[0, 1, 2, 4, 5]], anomaly[[0, 1, 2, 4, 5]])
    first_bad = _validate_line(np.array([80.0, 20.0, 20.1, 19.9, 20.0]), 2.0, 15, 3.0, 10)
    assert np.isnan(first_bad[0])
    assert np.all(np.isfinite(first_bad[1:]))


def test_soft_bottom_discrimination_edge_stays_stable():
    sv = np.full((4, 100), -80.0)
    sv[:, 35:48] = -44.0  # diffuse vegetation layer above peak threshold
    sv[:, 50:58] = -20.0
    bottom = detect_bottom_enhanced(_bottom_ds(sv), smoothing_window=1,
                                    peak_threshold=-30, discrimination_threshold=-50,
                                    offset_m=0.0)
    assert np.all(np.isfinite(bottom))
    assert np.ptp(bottom) < 1.0
    assert np.nanmedian(bottom) < 50


def test_search_bounds_and_shallow_bottom():
    sv = np.full((3, 80), -80.0)
    sv[:, 5:12] = -20.0
    sv[:, 30:40] = -10.0
    ds = _bottom_ds(sv)
    shallow = detect_bottom_afsc(ds, search_min=2, search_max=20, window_len=1, offset_m=0)
    assert np.all(shallow < 20)
    excluded = detect_bottom_afsc(ds, search_min=20, search_max=25, window_len=1, offset_m=0)
    assert np.all(np.isnan(excluded))


@pytest.mark.parametrize("method", ["basic", "enhanced", "afsc"])
def test_source_selection_raw_corrected_fallback_and_raw_immutable(method):
    raw = np.full((4, 80), -80.0)
    raw[:, 15:22] = -20.0
    corrected = np.full_like(raw, -80.0)
    corrected[:, 45:54] = -20.0
    ds = _bottom_ds(raw, corrected=corrected)
    original = ds.Sv.values.copy()
    kwargs = {"offset_m": 0.0}
    if method == "basic":
        kwargs.update(threshold=-25, bin_skip_from_surface=0)
    elif method == "enhanced":
        kwargs.update(smoothing_window=1, peak_threshold=-30, discrimination_threshold=-40)
    else:
        kwargs.update(window_len=1, search_min=2, peak_threshold=-30)
    raw_bottom = detect_bottom(ds, method=method, source="Sv", **kwargs)
    corrected_bottom = detect_bottom(ds, method=method, source="Sv_corrected", **kwargs)
    assert np.nanmedian(raw_bottom) < 30
    assert np.nanmedian(corrected_bottom) > 40
    np.testing.assert_array_equal(ds.Sv.values, original)
    no_corrected = _bottom_ds(raw)
    fallback = detect_bottom(no_corrected, method=method, source="Sv_corrected", **kwargs)
    np.testing.assert_allclose(fallback, raw_bottom, equal_nan=True)


def test_smooth_ping_does_not_spread_strong_echo_into_nan_gap():
    ping = np.full(41, -80.0)
    ping[0:5] = 10.0
    ping[15:20] = np.nan
    smoothed = _smooth_ping(ping, window_len=11)
    assert np.all(np.isnan(smoothed[15:20]))
    assert smoothed[14] < -70.0


def test_processing_tab_bottom_controls_offscreen_roundtrip(monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from src.gui.property_panel import ProcessingTab

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings("Echopype", "FishAcoustics")
    previous = settings.value("last_config")
    settings.remove("last_config")
    try:
        tab = ProcessingTab()
        assert tab.combo_bottom_method.currentText() == "enhanced"
        assert tab.bottom_advanced_body.isHidden()
        tab.bottom_advanced_button.setChecked(True)
        assert not tab.bottom_advanced_body.isHidden()
        tab.combo_bottom_method.setCurrentText("basic")
        assert tab.bottom_layout.isRowVisible(tab.spin_bottom_thr)
        tab.combo_bottom_method.setCurrentText("afsc")
        assert tab.bottom_layout.isRowVisible(tab.spin_peak_thr)
        tab.combo_bottom_method.setCurrentText("enhanced")
        values = {"method": "afsc", "source": "Sv", "search_min": 3.5,
                  "search_max": None, "offset_m": 1.2, "threshold": -42.0,
                  "bin_skip_from_surface": 123, "peak_threshold": -38.0,
                  "discrimination_threshold": -49.0, "saturation_threshold": -58.0,
                  "backstep": 27.0, "max_slope_m_per_ping": 3.5,
                  "min_echo_length_m": 0.4, "second_echo_suppression": False,
                  "validation_window": 17, "validation_threshold": 4.2,
                  "max_dropout_pings": 12, "smoothing_window": 13, "window_len": 15}
        tab.load_from_config({"processing": {"bottom_detection": values}})
        actual = tab.get_bottom_config()
        assert all(actual[key] == value for key, value in values.items())
        assert len(values) == 19
    finally:
        settings.remove("last_config")
        if previous is not None:
            settings.setValue("last_config", previous)
        app.processEvents()
