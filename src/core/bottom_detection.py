"""增强底部检测模块：多种算法支持

参考：
- Matecho BottomDetectionMatecho.m：双阈值检测 + 相关性验证
- pyEcholab afsc_bot_detector.py：平滑处理 + echo envelope 检测

功能：
- basic：基础阈值检测（保留原有实现）
- enhanced：增强检测（平滑 + 双阈值 + 相关性验证）
- afsc：AFSC 算法（Hanning 平滑 + echo envelope）
"""

import logging
from collections.abc import Callable
from enum import Enum

import numpy as np
import xarray as xr
from scipy.signal import windows

from src.core.utils import get_sv_array, get_vertical_coords_2d

logger = logging.getLogger("fish_acoustics")


class BottomMethod(Enum):
    """底部检测方法枚举"""
    BASIC = "basic"
    ENHANCED = "enhanced"
    AFSC = "afsc"


def _smooth_ping(ping: np.ndarray, window_len: int = 11, window_type: str = "hanning") -> np.ndarray:
    """平滑单个 ping 数据

    Parameters
    ----------
    ping : np.ndarray
        1D 数组，单个 ping 的 Sv 数据
    window_len : int
        窗口长度（奇数）
    window_type : str
        窗口类型："hanning" 或 "hamming"

    Returns
    -------
    np.ndarray
        平滑后的数据
    """
    if window_len < 3:
        return ping.copy()

    # 确保窗口长度为奇数
    if window_len % 2 == 0:
        window_len += 1

    # 创建窗口
    if window_type == "hanning":
        win = windows.hann(window_len)
    elif window_type == "hamming":
        win = windows.hamming(window_len)
    else:
        win = windows.hann(window_len)

    # 归一化
    win = win / win.sum()

    # 有限样本归一化卷积，避免 NaN 区域被强底回波抬高。
    finite = np.isfinite(ping)
    if not finite.any():
        return ping.copy()
    numerator = np.convolve(np.where(finite, ping, 0.0), win, mode="same")
    denominator = np.convolve(finite.astype(float), win, mode="same")
    smoothed = np.divide(numerator, denominator, out=np.full_like(numerator, np.nan), where=denominator > 0)
    smoothed[~finite] = np.nan

    return smoothed


def _backstep_depth(sv: np.ndarray, depth: np.ndarray, peak_idx: int, backstep: float,
                    lower_idx: int, contiguous: bool = True) -> float | None:
    """返回 Sv 从阈值上方下穿时的近边样本深度。"""
    threshold = float(sv[peak_idx]) - float(backstep)
    idx = peak_idx
    while idx >= lower_idx and np.isfinite(sv[idx]) and sv[idx] >= threshold:
        idx -= 1
    if idx < lower_idx or not np.isfinite(sv[idx]) or idx + 1 > peak_idx:
        return float(depth[min(peak_idx, len(depth) - 1)])
    return float(depth[idx]) if np.isfinite(depth[idx]) else None


def _suppress_second_echo(segments: list[np.ndarray], sv: np.ndarray, depth: np.ndarray,
                          peak_threshold: float, max_diff_db: float = 10.0) -> np.ndarray | None:
    """只有强度接近最强候选的整数倍浅层回波才替代该候选。"""
    if not segments:
        return None
    ranked = sorted(segments, key=lambda seg: float(np.nanmax(sv[seg])), reverse=True)
    selected = ranked[0]
    selected_peak = int(selected[np.nanargmax(sv[selected])])
    selected_sv = float(sv[selected_peak])
    selected_depth = float(depth[selected_peak])
    for primary in ranked[1:]:
        primary_peak = int(primary[np.nanargmax(sv[primary])])
        primary_sv = float(sv[primary_peak])
        primary_depth = float(depth[primary_peak])
        if primary_depth >= selected_depth:
            continue
        ratio = selected_depth / max(primary_depth, 0.1)
        if (1.75 <= ratio <= 2.25 and primary_sv >= peak_threshold
                and primary_sv >= selected_sv - max_diff_db):
            return primary
    return selected


def _validate_line(values: np.ndarray, max_slope: float, window: int, threshold: float,
                   max_dropout: int) -> np.ndarray:
    """对异常跳变置 NaN；多个连续缺测后允许重新捕获。"""
    out = values.copy()
    finite_indices = np.flatnonzero(np.isfinite(out))
    if finite_indices.size >= 3 and finite_indices[0] == 0:
        later = finite_indices[1:min(6, finite_indices.size)]
        cluster = out[later]
        ref = float(np.median(cluster))
        mad = float(np.median(np.abs(cluster - ref)))
        gap = max(1, int(later[0]))
        if abs(out[0] - ref) > max_slope * gap + threshold * max(mad, 0.1):
            out[0] = np.nan
    history: list[tuple[int, float]] = []
    dropout = 0
    for i, value in enumerate(out):
        if not np.isfinite(value):
            dropout += 1
            if dropout > max_dropout:
                history.clear()
            continue
        if history:
            gap = i - history[-1][0]
            recent = np.array([v for _, v in history[-max(1, window):]])
            ref = float(np.median(recent))
            mad = float(np.median(np.abs(recent - ref))) if recent.size else 0.0
            allowance = max_slope * gap + threshold * max(mad, 0.1)
            if len(history) >= 2 and abs(value - ref) > allowance:
                out[i] = np.nan
                dropout += 1
                if dropout > max_dropout:
                    history.clear()
                continue
        history.append((i, float(value)))
        dropout = 0
    return out


def _find_echo_envelope(
    ping: np.ndarray,
    peak_idx: int,
    threshold: float,
    search_min_idx: int,
    contiguous: bool = True,
) -> float | None:
    """找 echo envelope 的近边（底部位置）

    Parameters
    ----------
    ping : np.ndarray
        平滑后的 ping 数据
    peak_idx : int
        峰值位置索引
    threshold : float
        阈值 = peak_value - backstep
    search_min_idx : int
        最小搜索索引（避开 ringdown）
    contiguous : bool
        是否要求连续

    Returns
    -------
    float or None
        底部位置（插值后的索引），未找到返回 None
    """
    try:
        if peak_idx <= search_min_idx:
            return None

        # 从峰值向近场搜索
        near_envelope_samples = []
        for idx in range(peak_idx, search_min_idx - 1, -1):
            if ping[idx] > threshold:
                near_envelope_samples.append(idx)
            elif contiguous and near_envelope_samples:
                break

        if not near_envelope_samples:
            return None

        # 找到第一个低于阈值的点（近边）
        near_idx = near_envelope_samples[-1]

        # 插值提高精度
        if near_idx > 0 and near_idx < len(ping) - 1:
            # 找到阈值穿越点
            if ping[near_idx - 1] < threshold:
                # 线性插值
                frac = (threshold - ping[near_idx - 1]) / (ping[near_idx] - ping[near_idx - 1])
                return near_idx - 1 + frac

        return float(near_idx)

    except Exception:
        return None


def detect_bottom_basic(
    ds_Sv: xr.Dataset,
    threshold: float = -40.0,
    offset_m: float = 0.5,
    bin_skip_from_surface: int = 200,
    source: str = "Sv_corrected",
    search_min: float | None = None,
    search_max: float | None = None,
) -> np.ndarray:
    """基础底部检测（当前实现）

    Parameters
    ----------
    ds_Sv : xr.Dataset
        Sv 数据集
    threshold : float
        阈值 (dB)
    offset_m : float
        底部偏移 (米)
    bin_skip_from_surface : int
        跳过表面样本数

    Returns
    -------
    np.ndarray
        底部深度数组 (米)，shape=(n_pings,)
    """
    Sv = get_sv_array(ds_Sv, source=source)
    n_pings, n_samples = Sv.shape
    depth_2d = get_vertical_coords_2d(ds_Sv, n_pings=n_pings)

    if isinstance(threshold, (tuple, list)):
        if len(threshold) != 2:
            raise ValueError("threshold tuple must contain (tmin, tmax)")
        tmin, tmax = float(threshold[0]), float(threshold[1])
    else:
        tmin = float(threshold)
        tmax = tmin + 10.0

    skip = max(0, int(bin_skip_from_surface))
    bottom_depth = np.full(n_pings, np.nan, dtype=np.float64)
    if skip >= n_samples:
        return bottom_depth

    offset = float(offset_m)
    for ping_idx in range(n_pings):
        sv_slice = Sv[ping_idx, skip:]
        depth_slice = depth_2d[ping_idx, skip:]
        mask = (sv_slice > tmin) & (sv_slice < tmax) & np.isfinite(depth_slice)
        if search_min is not None:
            mask &= depth_slice >= search_min
        if search_max is not None and search_max > 0:
            mask &= depth_slice <= search_max
        hits = np.flatnonzero(mask)
        if hits.size > 0:
            bottom_depth[ping_idx] = float(depth_slice[hits[0]]) - offset

    return bottom_depth


def detect_bottom_enhanced(
    ds_Sv: xr.Dataset,
    peak_threshold: float = -40.0,
    discrimination_threshold: float = -50.0,
    saturation_threshold: float = -60.0,
    validation_window: int = 15,
    validation_threshold: float = 3.0,
    smoothing_window: int = 11,
    offset_m: float = 0.5,
    progress_callback: Callable[[int, int], None] | None = None,
    search_min: float = 2.0,
    search_max: float | None = None,
    min_echo_length_m: float = 0.0,
    second_echo_suppression: bool = True,
    max_slope_m_per_ping: float = 2.0,
    max_dropout_pings: int = 10,
    source: str = "Sv_corrected",
    backstep: float = 25.0,
) -> np.ndarray:
    """增强底部检测（参考 Matecho）

    算法流程：
    1. 平滑处理（Hanning 窗口）
    2. 表面饱和去除
    3. 找超过峰值阈值的 Sv 极大值
    4. 从极大值回溯找判别阈值穿越点
    5. 相关性验证（std15）

    Parameters
    ----------
    ds_Sv : xr.Dataset
        Sv 数据集
    peak_threshold : float
        峰值阈值 (dB)，默认 -40
    discrimination_threshold : float
        判别阈值 (dB)，默认 -50
    saturation_threshold : float
        饱和阈值 (dB)，默认 -60
    validation_window : int
        相关性验证窗口大小（前 N 个 ping），默认 15
    validation_threshold : float
        相关性验证倍数，默认 3.0
    smoothing_window : int
        平滑窗口长度，默认 11
    offset_m : float
        底部偏移 (米)
    progress_callback : callable, optional
        进度回调函数

    Returns
    -------
    np.ndarray
        底部深度数组 (米)，shape=(n_pings,)
    """
    Sv = get_sv_array(ds_Sv, source=source)  # (n_pings, n_samples)
    n_pings, _n_samples = Sv.shape
    depth_2d = get_vertical_coords_2d(ds_Sv, n_pings=n_pings)  # (n_pings, n_samples)

    bottom_depth = np.full(n_pings, np.nan)

    for ping_idx in range(n_pings):
        sv_ping = Sv[ping_idx, :]

        # 跳过全 NaN 的 ping
        if np.all(np.isnan(sv_ping)):
            continue

        # 1. 平滑处理
        sv_smoothed = _smooth_ping(sv_ping, window_len=smoothing_window)

        depth_ping = depth_2d[ping_idx]
        valid = np.isfinite(depth_ping) & np.isfinite(sv_smoothed) & (depth_ping >= search_min)
        if search_max is not None and search_max > 0:
            valid &= depth_ping <= search_max
        sv_smoothed[~valid] = np.nan
        candidates = np.flatnonzero(sv_smoothed >= discrimination_threshold)
        if not candidates.size:
            continue
        # 连续段按峰值强度排序；较强底部候选优先，避免尾部/二次回波最后命中。
        cuts = np.flatnonzero(np.diff(candidates) > 1) + 1
        segments = np.split(candidates, cuts)
        segments = [seg for seg in segments if np.nanmax(sv_smoothed[seg]) >= peak_threshold
                    and abs(depth_ping[seg[-1]] - depth_ping[seg[0]]) >= min_echo_length_m]
        if not segments:
            continue
        seg = max(segments, key=lambda x: float(np.nanmax(sv_smoothed[x])))
        if second_echo_suppression:
            seg = _suppress_second_echo(segments, sv_smoothed, depth_ping, peak_threshold)
        peak_idx = int(seg[np.nanargmax(sv_smoothed[seg])])
        bottom = _backstep_depth(sv_smoothed, depth_ping, peak_idx, backstep, int(np.flatnonzero(valid)[0]))
        if bottom is not None:
            bottom_depth[ping_idx] = bottom - float(offset_m)

        if progress_callback:
            progress_callback(ping_idx + 1, n_pings)

    # 统计
    bottom_depth = _validate_line(bottom_depth, max_slope_m_per_ping, validation_window,
                                  validation_threshold, max_dropout_pings)
    n_valid = int(np.isfinite(bottom_depth).sum())
    n_total = n_pings
    pct = 100.0 * n_valid / n_total if n_total > 0 else 0.0
    logger.info(f"增强底部检测完成: {n_valid}/{n_total} 个 ping 有效 ({pct:.1f}%)")
    logger.info(f"  参数: peak={peak_threshold}dB, disc={discrimination_threshold}dB, "
                f"sat={saturation_threshold}dB, window={validation_window}")

    return bottom_depth


def detect_bottom_afsc(
    ds_Sv: xr.Dataset,
    search_min: float = 2.0,
    window_len: int = 11,
    backstep: float = 35.0,
    offset_m: float = 0.5,
    progress_callback: Callable[[int, int], None] | None = None,
    search_max: float | None = None,
    peak_threshold: float = -40.0,
    second_echo_suppression: bool = True,
    max_slope_m_per_ping: float = 2.0,
    validation_window: int = 15,
    validation_threshold: float = 3.0,
    max_dropout_pings: int = 10,
    source: str = "Sv_corrected",
) -> np.ndarray:
    """AFSC 底部检测算法（参考 pyEcholab）

    算法流程：
    1. 平滑处理（Hanning 窗口）
    2. 找到超过最小检测深度的最大 Sv
    3. 计算阈值 = max_Sv - backstep
    4. 回溯找 echo envelope 的近边

    Parameters
    ----------
    ds_Sv : xr.Dataset
        Sv 数据集
    search_min : float
        最小检测深度 (米)，避开 ringdown
    window_len : int
        Hanning 窗口长度
    backstep : float
        回步值 (dB)
    offset_m : float
        底部偏移 (米)
    progress_callback : callable, optional
        进度回调函数

    Returns
    -------
    np.ndarray
        底部深度数组 (米)，shape=(n_pings,)
    """
    Sv = get_sv_array(ds_Sv, source=source)  # (n_pings, n_samples)
    n_pings, n_samples = Sv.shape
    depth_2d = get_vertical_coords_2d(ds_Sv, n_pings=n_pings)  # (n_pings, n_samples)

    # 初始化底部深度数组
    bottom_depth = np.full(n_pings, np.nan)

    for ping_idx in range(n_pings):
        sv_ping = Sv[ping_idx, :]
        depth_ping = depth_2d[ping_idx]

        # 跳过全 NaN 的 ping
        if np.all(np.isnan(sv_ping)):
            continue

        # 逐 ping 找到最小检测深度对应的索引
        mask = np.isfinite(depth_ping) & (depth_ping >= search_min)
        if search_max is not None and search_max > 0:
            mask &= depth_ping <= search_max
        candidates = np.flatnonzero(mask)
        if candidates.size == 0:
            continue
        search_min_idx = int(candidates[0])

        # 1. 平滑处理
        sv_smoothed = _smooth_ping(sv_ping, window_len=window_len)

        # 2. 找到超过最小深度的最大 Sv
        sv_beyond_min = np.where(mask[search_min_idx:], sv_smoothed[search_min_idx:], np.nan)
        valid_beyond = sv_beyond_min[np.isfinite(sv_beyond_min)]

        if len(valid_beyond) == 0:
            continue

        max_Sv = np.max(valid_beyond)
        if max_Sv < peak_threshold:
            continue
        peak_segments = np.flatnonzero(np.isfinite(sv_beyond_min) & (sv_beyond_min >= peak_threshold))
        if not peak_segments.size:
            continue
        peak_segs = np.split(peak_segments, np.flatnonzero(np.diff(peak_segments) > 1) + 1)
        peak_segs = [seg + search_min_idx for seg in peak_segs]
        max_idx_local = np.nanargmax(sv_beyond_min)
        max_idx = max_idx_local + search_min_idx
        if second_echo_suppression:
            chosen = _suppress_second_echo(peak_segs, sv_smoothed, depth_ping, peak_threshold)
            max_idx = int(chosen[np.nanargmax(sv_smoothed[chosen])])
            max_Sv = float(sv_smoothed[max_idx])

        # 3. 计算阈值
        threshold = max_Sv - backstep

        # 4. 回溯找 echo envelope 的近边
        bottom_idx = _find_echo_envelope(
            sv_smoothed,
            peak_idx=max_idx,
            threshold=threshold,
            search_min_idx=search_min_idx,
            contiguous=True,
        )

        if bottom_idx is not None:
            # 插值获取精确深度（逐 ping 坐标，减去 offset_m 以抬离海底盲区）
            idx_floor = min(int(np.floor(bottom_idx)), n_samples - 1)
            idx_ceil = min(int(np.ceil(bottom_idx)), n_samples - 1)
            if idx_floor == idx_ceil:
                d_val = float(depth_ping[idx_floor])
                if np.isfinite(d_val):
                    bottom_depth[ping_idx] = d_val - float(offset_m)
            else:
                frac = bottom_idx - idx_floor
                d_floor = float(depth_ping[idx_floor])
                d_ceil = float(depth_ping[idx_ceil])
                if np.isfinite(d_floor) and np.isfinite(d_ceil):
                    bottom_depth[ping_idx] = d_floor + frac * (d_ceil - d_floor) - float(offset_m)

        if progress_callback:
            progress_callback(ping_idx + 1, n_pings)

    bottom_depth = _validate_line(bottom_depth, max_slope_m_per_ping, validation_window,
                                  validation_threshold, max_dropout_pings)
    n_valid = int(np.isfinite(bottom_depth).sum())
    logger.info(f"AFSC 底部检测完成: {n_valid}/{n_pings} 个 ping 有效 ({100*n_valid/n_pings:.1f}%)")
    logger.info(f"  参数: search_min={search_min}m, window={window_len}, backstep={backstep}dB")

    return bottom_depth


def validate_bottom_line(
    bottom_depth: np.ndarray,
    validation_window: int = 15,
    validation_threshold: float = 3.0,
    min_std: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """底部线相关性验证（可单独调用）

    Parameters
    ----------
    bottom_depth : np.ndarray
        底部深度数组 (米)，shape=(n_pings,)
    validation_window : int
        验证窗口大小
    validation_threshold : float
        验证倍数
    min_std : float, optional
        最小标准差（米），默认 2 倍中位深度分辨率

    Returns
    -------
    tuple[np.ndarray, np.ndarray]
        (validated_bottom, relevance)
        - validated_bottom: 验证后的底部深度（无效位置为 NaN）
        - relevance: 有效性标记（0=无效, 1=有效）
    """
    n_pings = len(bottom_depth)
    validated = bottom_depth.copy()
    relevance = np.ones(n_pings, dtype=int)

    # 计算最小标准差
    if min_std is None:
        valid_diffs = np.abs(np.diff(bottom_depth[np.isfinite(bottom_depth)]))
        if len(valid_diffs) > 0:
            min_std = 2 * np.median(valid_diffs)
        else:
            min_std = 0.5  # 默认 0.5 米

    for i in range(1, n_pings):
        if not np.isfinite(bottom_depth[i]):
            relevance[i] = 0
            continue

        # 计算前 validation_window 个 ping 的标准差
        start_idx = max(0, i - validation_window)
        prev_bottoms = validated[start_idx:i]
        valid_prev = prev_bottoms[np.isfinite(prev_bottoms)]

        if len(valid_prev) > 1:
            std_prev = np.std(valid_prev)
            std_prev = max(std_prev, min_std)

            # 验证与前一个的差异
            prev_bottom = validated[i - 1]
            if np.isfinite(prev_bottom):
                diff = abs(bottom_depth[i] - prev_bottom)
                if diff > validation_threshold * std_prev:
                    relevance[i] = 0
                    validated[i] = np.nan  # 标记为无效

    n_valid = int(np.sum(relevance))
    logger.info(f"底部验证完成: {n_valid}/{n_pings} 个 ping 有效")

    return validated, relevance


def detect_bottom(
    ds_Sv: xr.Dataset,
    method: str = "basic",
    offset_m: float = 0.5,
    progress_callback: Callable[[int, int], None] | None = None,
    **kwargs,
) -> np.ndarray:
    """统一底部检测接口

    Parameters
    ----------
    ds_Sv : xr.Dataset
        Sv 数据集
    method : str
        检测方法："basic", "enhanced", "afsc"
    offset_m : float
        底部偏移 (米)
    progress_callback : callable, optional
        进度回调函数
    **kwargs
        传递给具体检测方法的参数

    Returns
    -------
    np.ndarray
        底部深度数组 (米)，shape=(n_pings,)
    """
    if method == "basic":
        return detect_bottom_basic(
            ds_Sv,
            threshold=kwargs.get("threshold", -40.0),
            offset_m=offset_m,
            bin_skip_from_surface=kwargs.get("bin_skip_from_surface", 200),
            source=kwargs.get("source", "Sv_corrected"),
            search_min=kwargs.get("search_min"),
            search_max=kwargs.get("search_max"),
        )
    elif method == "enhanced":
        return detect_bottom_enhanced(
            ds_Sv,
            peak_threshold=kwargs.get("peak_threshold", -40.0),
            discrimination_threshold=kwargs.get("discrimination_threshold", -50.0),
            saturation_threshold=kwargs.get("saturation_threshold", -60.0),
            validation_window=kwargs.get("validation_window", 15),
            validation_threshold=kwargs.get("validation_threshold", 3.0),
            smoothing_window=kwargs.get("smoothing_window", 11),
            search_min=kwargs.get("search_min", 2.0), search_max=kwargs.get("search_max"),
            min_echo_length_m=kwargs.get("min_echo_length_m", 0.0),
            second_echo_suppression=kwargs.get("second_echo_suppression", True),
            max_slope_m_per_ping=kwargs.get("max_slope_m_per_ping", 2.0),
            max_dropout_pings=kwargs.get("max_dropout_pings", 10),
            source=kwargs.get("source", "Sv_corrected"), backstep=kwargs.get("backstep", 25.0),
            offset_m=offset_m,
            progress_callback=progress_callback,
        )
    elif method == "afsc":
        return detect_bottom_afsc(
            ds_Sv,
            search_min=kwargs.get("search_min", 2.0),
            window_len=kwargs.get("window_len", 11),
            backstep=kwargs.get("backstep", 35.0),
            search_max=kwargs.get("search_max"), peak_threshold=kwargs.get("peak_threshold", -40.0),
            second_echo_suppression=kwargs.get("second_echo_suppression", True),
            max_slope_m_per_ping=kwargs.get("max_slope_m_per_ping", 2.0),
            validation_window=kwargs.get("validation_window", 15),
            validation_threshold=kwargs.get("validation_threshold", 3.0),
            max_dropout_pings=kwargs.get("max_dropout_pings", 10), source=kwargs.get("source", "Sv_corrected"),
            offset_m=offset_m,
            progress_callback=progress_callback,
        )
    else:
        raise ValueError(f"不支持的底部检测方法: {method}")
