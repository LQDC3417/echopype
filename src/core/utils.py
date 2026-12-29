"""通用工具：配置加载、日志、路径管理、内存监控

注意：build_analysis_mask 已移至 src.core.region 模块，保留此处的兼容导入。
"""

import logging
import os
from pathlib import Path

import numpy as np
import xarray as xr
import yaml

# 兼容导入：旧代码可能从 utils 导入 build_analysis_mask

# 核心模块统一使用 "fish_acoustics" logger（见项目约定）
logger = logging.getLogger("fish_acoustics")


def squeeze_sv(sv: np.ndarray) -> np.ndarray:
    """将 3D Sv 数组降维为 2D（取第一个 channel）。"""
    if sv.ndim == 3:
        return sv[0]
    return sv


def sv_to_linear(Sv: np.ndarray) -> np.ndarray:
    """将 Sv(dB) 转换为线性值，NaN 保留为 NaN。

    注意：下游使用 np.nansum 时，NaN 区域贡献为零，计算均值前应排除缺测。
    """
    return np.where(np.isfinite(Sv), 10.0 ** (Sv / 10.0), np.nan)


def linear_mean_sv_db(values) -> float:
    """有限 Sv 样本在线性域求均值后转回 dB，无有效功率时返回 NaN。"""
    values = np.asarray(values, dtype=np.float64)
    finite = values[np.isfinite(values)]
    if not finite.size:
        return np.nan
    power = np.mean(sv_to_linear(finite))
    return float(10 * np.log10(power)) if power > 0 else np.nan


def get_sv_array(ds_Sv: xr.Dataset, source: str | None = None) -> np.ndarray:
    """获取 Sv 2D 数组，优先使用去噪后的 Sv_corrected。

    Returns
    -------
    np.ndarray
        shape=(n_pings, n_samples)
    """
    if source not in (None, "Sv", "Sv_corrected"):
        raise ValueError("source must be 'Sv' or 'Sv_corrected'")
    var = source or ("Sv_corrected" if "Sv_corrected" in ds_Sv else "Sv")
    if var not in ds_Sv and var == "Sv_corrected":
        var = "Sv"
    sv = ds_Sv[var]
    if "channel" in sv.dims:
        sv = sv.isel(channel=0)
    return sv.transpose("ping_time", "range_sample").values


def _extract_best_1d_profile(values: np.ndarray) -> np.ndarray:
    """从 1D/2D 垂直坐标数组中提取有效覆盖最长的 1D 剖面，并用其他 ping 补齐缺失列。"""
    vals = np.asarray(values, dtype=np.float64)
    if vals.ndim == 1:
        return vals.copy()
    finite = np.isfinite(vals)
    counts = finite.sum(axis=1)
    if counts.size == 0 or counts.max() == 0:
        return np.full(vals.shape[1], np.nan, dtype=np.float64)
    best_ping = int(np.argmax(counts))
    coords = vals[best_ping].copy()
    missing = ~np.isfinite(coords)
    if missing.any():
        miss_indices = np.flatnonzero(missing)
        col_has_finite = finite[:, miss_indices].any(axis=0)
        if col_has_finite.any():
            fill_cols = miss_indices[col_has_finite]
            first_valid_rows = np.argmax(finite[:, fill_cols], axis=0)
            coords[fill_cols] = vals[first_valid_rows, fill_cols]
    return coords


def _fill_1d_nans_monotonic(coords: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    """内部 NaN 线性插值，首尾 NaN 按有效步长中位数线性外推（避免钳平）。"""
    out = np.asarray(coords, dtype=np.float64).copy()
    finite = np.isfinite(out)
    if not finite.any():
        return np.asarray(fallback, dtype=np.float64).copy()
    if finite.all():
        return out
    valid_idx = np.flatnonzero(finite)
    valid_vals = out[valid_idx]
    all_idx = np.arange(len(out))
    inner = (all_idx > valid_idx[0]) & (all_idx < valid_idx[-1]) & (~finite)
    if inner.any():
        out[inner] = np.interp(all_idx[inner], valid_idx, valid_vals)
    if valid_idx.size >= 2:
        step_diffs = np.diff(valid_vals) / np.diff(valid_idx)
        pos = step_diffs[np.isfinite(step_diffs) & (step_diffs > 0)]
        neg = step_diffs[np.isfinite(step_diffs) & (step_diffs < 0)]
        if pos.size:
            dr = float(np.median(pos))
        elif neg.size:
            dr = float(np.median(neg))
        else:
            dr = 1.0
    else:
        dr = 1.0
    first = int(valid_idx[0])
    if first > 0:
        lead_idx = np.arange(first)
        out[lead_idx] = out[first] + (lead_idx - first) * dr
    last = int(valid_idx[-1])
    if last < len(out) - 1:
        trail_idx = np.arange(last + 1, len(out))
        out[trail_idx] = out[last] + (trail_idx - last) * dr
    return out


def get_vertical_coords_2d(
    ds_Sv: xr.Dataset,
    n_pings: int | None = None,
    *,
    require_physical: bool = False,
) -> np.ndarray:
    """获取逐 ping 2D 垂直坐标 ``(n_pings, n_samples)``（depth 优先，回退 echo_range）。

    保留各 ping 的真实 NaN 与变间距；仅当无物理坐标且 ``require_physical=False``
    时回退到 ``range_sample`` 索引。
    """
    if n_pings is None:
        if "ping_time" in ds_Sv.sizes:
            n_pings = int(ds_Sv.sizes["ping_time"])
        elif "ping_time" in ds_Sv.coords:
            n_pings = int(np.asarray(ds_Sv["ping_time"].values).size)
        else:
            n_pings = 1

    coord_name = None
    for candidate in ("depth", "echo_range"):
        if candidate in ds_Sv:
            coord_name = candidate
            break

    if coord_name is None:
        if require_physical:
            raise ValueError("Dataset has no depth or echo_range in metres")
        logger.warning("数据集中无 depth/echo_range，使用 range_sample 作为 fallback（单位为 sample index，非米）")
        rs = np.asarray(ds_Sv["range_sample"].values, dtype=np.float64)
        return np.broadcast_to(rs, (n_pings, rs.size))

    data = ds_Sv[coord_name]
    if "channel" in data.dims:
        data = data.isel(channel=0)
    if "ping_time" in data.dims and "range_sample" in data.dims:
        data = data.transpose("ping_time", "range_sample")
    elif "range_sample" in data.dims:
        data = data.transpose("range_sample")
    for dim in list(data.dims):
        if dim not in ("ping_time", "range_sample") and data.sizes[dim] == 1:
            data = data.isel({dim: 0})

    values = np.asarray(data.values, dtype=np.float64)
    if values.ndim == 1:
        return np.broadcast_to(values, (n_pings, values.size))
    if values.ndim != 2 or values.shape[0] != n_pings:
        raise ValueError("vertical coordinate ping count does not match Sv")
    return values


def get_vertical_coords(ds_Sv: xr.Dataset) -> np.ndarray:
    """获取 1D 代表垂直坐标（depth 优先，fallback 到 echo_range → range_sample）。

    当存在多个 ping 时选取有效样本最多的 ping 并从其他 ping 补齐缺失列；
    残余首尾 NaN 按有效步长线性外推，避免钳平。

    Returns
    -------
    np.ndarray
        1D 垂直坐标数组，shape=(n_samples,)
    """
    range_sample = np.asarray(ds_Sv["range_sample"].values, dtype=np.float64)

    coord_name = None
    for candidate in ("depth", "echo_range"):
        if candidate in ds_Sv:
            coord_name = candidate
            break

    if coord_name is None:
        logger.warning("数据集中无 depth/echo_range，使用 range_sample 作为 fallback（单位为 sample index，非米）")
        return range_sample

    data = ds_Sv[coord_name]
    if "channel" in data.dims:
        data = data.isel(channel=0)
    if "ping_time" in data.dims and "range_sample" in data.dims:
        data = data.transpose("ping_time", "range_sample")
    elif "range_sample" in data.dims:
        data = data.transpose("range_sample")
    for dim in list(data.dims):
        if dim not in ("ping_time", "range_sample") and data.sizes[dim] == 1:
            data = data.isel({dim: 0})

    return vertical_profile(data.values, range_sample)


def vertical_profile(values, range_sample):
    """由已缓存的垂直坐标生成标尺剖面，避免重复读取惰性数据。"""
    coords = _extract_best_1d_profile(values)
    return _fill_1d_nans_monotonic(coords, range_sample)


def depth_resolution(depth: np.ndarray) -> float:
    """计算深度分辨率（相邻非零差值的单位：米/sample）。

    过滤零差值——EK80 数据存在大量重复深度值（填充），
    直接取 median(|diff|) 会被 0 拉低导致面积计算失效（P0 bug）。
    """
    if len(depth) > 1:
        depth_diffs = np.abs(np.diff(depth))
        non_zero_diffs = depth_diffs[depth_diffs > 0]
        if len(non_zero_diffs) > 0:
            return float(np.median(non_zero_diffs))
    return 0.1


def ping_resolution(ping_time: np.ndarray) -> float:
    """计算 ping 时间分辨率（相邻 ping 间隔，单位：秒）。

    ping_time 可能是 datetime64 或数值（float/秒）。
    """
    if len(ping_time) > 1:
        if np.issubdtype(np.asarray(ping_time).dtype, np.datetime64):
            return float((np.diff(ping_time[:2]) / np.timedelta64(1, 's'))[0])
        return float(np.diff(ping_time[:2])[0])
    return 1.0


def load_config(config_path: str) -> dict:
    """加载 YAML 配置文件"""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def validate_config(config: dict) -> list[str]:
    """验证配置文件必要字段，返回错误列表（空列表 = 通过）。"""
    if not isinstance(config, dict):
        return ["配置必须是 YAML 字典"]
    errors = []
    required = ["reservoir", "input", "processing", "output"]
    for key in required:
        if key not in config:
            errors.append(f"配置文件缺少必要字段: {key}")
        elif not isinstance(config[key], dict):
            errors.append(f"配置字段 {key} 必须是字典")

    for section, field in (("reservoir", "name"), ("input", "raw_dir"), ("output", "dir")):
        if isinstance(config.get(section), dict):
            value = config[section].get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"配置缺少有效的 {section}.{field}")

    return errors


def setup_logging(reservoir_name: str, output_dir: str) -> logging.Logger:
    """设置日志"""
    log_dir = Path(output_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("fish_acoustics")

    # 避免重复添加 handler
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)

    # 文件处理器
    fh = logging.FileHandler(log_dir / f"{reservoir_name}.log", encoding="utf-8")
    fh.setLevel(logging.INFO)

    # 控制台处理器
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)

    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    fh.setFormatter(formatter)
    ch.setFormatter(formatter)

    logger.addHandler(fh)
    logger.addHandler(ch)

    return logger


def get_output_dir(config: dict) -> Path:
    """获取输出目录并创建"""
    output_dir = Path(config["output"]["dir"])
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


# ── 内存监控 ──────────────────────────────────────────────

def get_memory_usage() -> dict:
    """获取当前进程内存使用情况。

    Returns
    -------
    dict
        - rss_mb: 物理内存使用 (MB)
        - vms_mb: 虚拟内存使用 (MB)
        - percent: 内存使用百分比
    """
    try:
        import psutil
        process = psutil.Process(os.getpid())
        mem = process.memory_info()
        return {
            "rss_mb": mem.rss / 1024 / 1024,
            "vms_mb": mem.vms / 1024 / 1024,
            "percent": process.memory_percent(),
        }
    except ImportError:
        # psutil 不可用时返回 0（无数据，不伪造）
        return {
            "rss_mb": 0.0,
            "vms_mb": 0.0,
            "percent": 0.0,
        }


def log_memory_usage(label: str = "") -> None:
    """记录内存使用情况到日志。"""
    mem = get_memory_usage()
    logger.info(
        f"[内存{f' {label}' if label else ''}] "
        f"RSS: {mem['rss_mb']:.1f} MB, "
        f"VMS: {mem['vms_mb']:.1f} MB, "
        f"占比: {mem['percent']:.1f}%"
    )


def optimize_array_dtype(arr: np.ndarray, target_dtype=np.float32) -> np.ndarray:
    """优化数组数据类型以减少内存占用。

    Parameters
    ----------
    arr : np.ndarray
        输入数组
    target_dtype : np.dtype
        目标数据类型，默认 float32

    Returns
    -------
    np.ndarray
        转换后的数组
    """
    if arr.dtype == target_dtype:
        return arr
    if np.issubdtype(arr.dtype, np.floating):
        return arr.astype(target_dtype)
    return arr
