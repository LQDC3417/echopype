"""密度估算模块：ABC / NASC → 鱼类密度（支持深度分层）"""

import logging

import numpy as np
import pandas as pd
import xarray as xr

from src.core.utils import get_sv_array, linear_mean_sv_db, sv_to_linear

logger = logging.getLogger("fish_acoustics")

# ── 辅助函数 ──────────────────────────────────────────────

def abc_integral(sv_linear: np.ndarray, dr: np.ndarray, axis=None):
    """ABC 积分单一来源：ABC = ∫ Sv_linear × dr。

    Parameters
    ----------
    sv_linear : np.ndarray
        线性 Sv（10^(Sv/10)），NaN 视为 0 贡献
    dr : np.ndarray
        深度分辨率（米/sample），与 sv_linear 可广播
    axis : int, optional
        沿哪个轴积分；None 时整体求和返回标量

    Returns
    -------
    float 或 np.ndarray
        ABC 值（m²/m²）
    """
    return np.nansum(sv_linear * dr, axis=axis)


def _get_depth_resolution(ds_Sv: xr.Dataset) -> np.ndarray:
    """获取深度分辨率 dr，shape 与 Sv 一致 (n_pings, n_samples) 或 (n_samples,)。"""
    sv = get_sv_array(ds_Sv)
    if "echo_range" not in ds_Sv:
        return np.ones_like(sv)
    er = ds_Sv["echo_range"]
    if "channel" in er.dims:
        er = er.isel(channel=0)
    if "ping_time" in er.dims:
        er = er.transpose("ping_time", "range_sample").values
    else:
        er = er.transpose("range_sample").values
    if er.shape[-1] < 2:
        raise ValueError("至少需要两个深度样本才能确定积分采样厚度")
    dr = np.abs(np.diff(er, axis=-1))
    forward = np.concatenate([dr, dr[..., -1:]], axis=-1)
    previous = np.concatenate([dr[..., :1], dr], axis=-1)
    # 有效段末点沿用前一采样厚度，与完整 ping 的末点规则一致；缺测点不补数据。
    dr = np.where(np.isfinite(er) & ~np.isfinite(forward), previous, forward)
    return np.broadcast_to(dr, sv.shape)



def density_from_abc(abc: float, ts_default_db: float = -30.0) -> float:
    """ABC → 鱼类密度 (ind/ha)。

    ρ = ABC / σ_bs × 10000，σ_bs = 10^(TS/10)
    项目内密度换算的单一来源（回声积分 integration.py 与本模块共用）。
    """
    sigma_bs = 10 ** (ts_default_db / 10)
    return abc / sigma_bs * 10000


# ── 核心计算 ──────────────────────────────────────────────

def calculate_abc(
    ds_Sv: xr.Dataset,
    config: dict,
) -> pd.DataFrame:
    """
    计算 Area Backscattering Coefficient (ABC)

    ABC = ∫ Sv_linear × dz    [m²/m²]

    Parameters
    ----------
    ds_Sv : xr.Dataset
        包含 Sv 和 echo_range 的数据集
    config : dict
        配置字典

    Returns
    -------
    pd.DataFrame
        包含 ping_idx, ping_time, abc 的 DataFrame。没有有效 Sv 与厚度配对的 ping 为 NaN。
    """
    Sv = get_sv_array(ds_Sv)
    dr = _get_depth_resolution(ds_Sv)

    # nansum 对全缺测返回零，须先区分缺测与真实零散射。
    valid = np.isfinite(Sv) & np.isfinite(dr)
    integrated = abc_integral(sv_to_linear(Sv), np.where(valid, dr, np.nan), axis=1)
    abc = np.where(valid.any(axis=1), integrated, np.nan)

    ping_time = ds_Sv["ping_time"].values

    df = pd.DataFrame({
        "ping_idx": np.arange(len(ping_time)),
        "ping_time": ping_time,
        "abc": abc,
    })

    logger.info("ABC 计算完成: mean=%.6f m²/m²", df["abc"].mean())
    return df


# ── 统计摘要 ──────────────────────────────────────────────

def sv_statistics_summary(
    ds_Sv: xr.Dataset,
    transect_ids: np.ndarray | None = None,
) -> pd.DataFrame:
    """Sv 统计摘要（按 transect 分组）。

    Parameters
    ----------
    ds_Sv : xr.Dataset
    transect_ids : np.ndarray, optional
        transect ID 数组，shape=(n_pings,)。默认全部视为 1 个 transect。

    Returns
    -------
    pd.DataFrame
        每行一个 transect。mean_sv 在线性域求均值后转回 dB，std_sv、分位数
        和极值在 dB 域计算。全缺测 transect 保留行，Sv 统计量为 NaN。
    """
    Sv = get_sv_array(ds_Sv)  # (n_pings, n_samples)

    if transect_ids is None:
        transect_ids = np.zeros(Sv.shape[0], dtype=int)

    records = []
    for tid in np.unique(transect_ids):
        sv_t = Sv[transect_ids == tid, :]
        sv_valid = sv_t[np.isfinite(sv_t)]

        quantiles = (np.percentile(sv_valid, [0, 5, 25, 50, 75, 95, 100])
                     if sv_valid.size else np.full(7, np.nan))
        minimum, p5, p25, median, p75, p95, maximum = quantiles

        records.append({
            "transect_id": int(tid),
            "n_pings": int((transect_ids == tid).sum()),
            "mean_sv": linear_mean_sv_db(sv_valid),
            "median_sv": median,
            "std_sv": float(np.std(sv_valid)) if sv_valid.size else np.nan,
            "p5_sv": p5,
            "p25_sv": p25,
            "p75_sv": p75,
            "p95_sv": p95,
            "min_sv": minimum,
            "max_sv": maximum,
            "nan_ratio": float(np.isnan(sv_t).sum() / sv_t.size) if sv_t.size else np.nan,
        })

    result = pd.DataFrame(records)
    logger.info(f"Sv 统计摘要完成: {len(result)} 个 transect")
    return result
