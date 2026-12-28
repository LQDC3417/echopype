"""鱼群识别模块：基于 Sv 阈值的鱼群检测与聚类"""

import logging

import numpy as np
import pandas as pd
import xarray as xr

from src.core.utils import depth_resolution, get_sv_array, get_vertical_coords, get_vertical_coords_2d, ping_resolution

logger = logging.getLogger("fish_acoustics")


def _build_edge_coords(center_coords: np.ndarray) -> np.ndarray:
    """将中心坐标转换为边缘坐标（长度 n -> n+1，兼容非均匀采样）。"""
    centers = np.asarray(center_coords, dtype=np.float64)
    if len(centers) < 2:
        return np.array([centers[0] - 0.5, centers[0] + 0.5], dtype=np.float64)

    edges = np.empty(len(centers) + 1, dtype=np.float64)
    edges[1:-1] = 0.5 * (centers[:-1] + centers[1:])
    edges[0] = centers[0] - 0.5 * (centers[1] - centers[0])
    edges[-1] = centers[-1] + 0.5 * (centers[-1] - centers[-2])
    return edges


def detect_schools(
    ds_Sv: xr.Dataset,
    config: dict,
) -> xr.DataArray:
    """
    鱼群检测：使用 echopype 公共 API detect_shoal

    Parameters
    ----------
    ds_Sv : xr.Dataset
        包含 Sv 变量的数据集。若已启用分析区域，应传入裁剪后的 ds_Sv。
    config : dict
        配置字典，需包含 school_detection 子项

    Returns
    -------
    xr.DataArray
        布尔 mask，True 表示鱼群区域
    """
    school_cfg = config.get("school_detection", {})
    method = school_cfg.get("method", "echoview")

    if method == "advanced":
        # 使用高级鱼群提取模块
        from src.core.shoal_extraction import extract_shoals
        mask_arr, df = extract_shoals(ds_Sv, config)
        # 转换为 xr.DataArray 以保持接口一致
        sv_dims = ds_Sv["Sv"].dims[-2:]
        return xr.DataArray(
            mask_arr,
            dims=sv_dims,
            coords={
                sv_dims[0]: ds_Sv["Sv"].coords[sv_dims[0]].values,
                sv_dims[1]: ds_Sv["Sv"].coords[sv_dims[1]].values,
            },
        )
    elif method != "echoview":
        raise ValueError(f"不支持的鱼群检测方法: {method}")

    from echopype.mask import detect_shoal

    channel = str(ds_Sv["channel"].values[0]) if "channel" in ds_Sv.dims else None

    # 优先使用去噪数据
    var_name = "Sv_corrected" if "Sv_corrected" in ds_Sv else "Sv"

    # 垂直坐标
    idim_center = get_vertical_coords(ds_Sv)

    # 确保单调递增：使用浅副本翻转，严禁原地修改原始 Sv / Sv_corrected
    ds_work = ds_Sv
    reversed_vertical = len(idim_center) > 1 and idim_center[0] > idim_center[-1]
    if reversed_vertical:
        idim_center = idim_center[::-1]
        ds_work = ds_Sv.copy(deep=False)
        ds_work[var_name] = (
            ds_Sv[var_name]
            .isel(range_sample=slice(None, None, -1))
            .assign_coords(range_sample=ds_Sv["range_sample"])
        )

    # 横向单位与 UI 参数一致：ping 序号（避免 datetime64[ns] 精度导致阈值失效）
    jdim_center = np.arange(ds_Sv.sizes["ping_time"], dtype=np.float64)

    idim = _build_edge_coords(idim_center)
    jdim = _build_edge_coords(jdim_center)

    params = {
        "var_name": var_name,
        "channel": channel,
        "idim": idim,
        "jdim": jdim,
        "thr": school_cfg.get("thr", -55.0),
        "mincan": tuple(school_cfg.get("mincan", [3.0, 10.0])),
        "maxlink": tuple(school_cfg.get("maxlink", [3.0, 15.0])),
        "minsho": tuple(school_cfg.get("minsho", [3.0, 15.0])),
    }

    logger.info(f"鱼群检测: method={method}, var={var_name}, thr={params['thr']}")
    mask = detect_shoal(ds_work, method=method, params=params)
    if reversed_vertical:
        mask = mask.isel(range_sample=slice(None, None, -1)).assign_coords(
            range_sample=ds_Sv["range_sample"]
        )

    n_detected = int(mask.sum().values)
    logger.info(f"检测到 {n_detected} 个鱼群像素")

    return mask


def schools_to_dataframe(
    mask: xr.DataArray,
    ds_Sv: xr.Dataset,
) -> pd.DataFrame:
    """
    将鱼群 mask 转换为 DataFrame，每个鱼群一行。

    Parameters
    ----------
    mask : xr.DataArray
        布尔 mask，True 表示鱼群区域
    ds_Sv : xr.Dataset
        包含 Sv 变量的数据集

    Returns
    -------
    pd.DataFrame
        每行一个鱼群，包含 school_id、位置、面积、平均 Sv 等
    """
    from scipy import ndimage

    labeled, num_features = ndimage.label(mask.values)

    if num_features == 0:
        return pd.DataFrame(columns=[
            "school_id", "ping_start", "ping_end",
            "depth_start", "depth_end", "area",
            "mean_sv", "centroid_depth",
        ])

    ping_time = ds_Sv["ping_time"].values
    depth = get_vertical_coords(ds_Sv)
    Sv = get_sv_array(ds_Sv)
    depth_2d = get_vertical_coords_2d(ds_Sv, n_pings=Sv.shape[0])
    ping_res_s = ping_resolution(ping_time)
    depth_res = depth_resolution(depth)

    records = []
    for i in range(1, num_features + 1):
        region = labeled == i
        rows, cols = np.where(region)

        if len(rows) == 0:
            continue

        ping_start = ping_time[rows.min()]
        ping_end = ping_time[rows.max()]

        sample_depths = depth_2d[rows, cols]
        finite_depths = sample_depths[np.isfinite(sample_depths)]
        if finite_depths.size > 0:
            depth_start = float(finite_depths.min())
            depth_end = float(finite_depths.max())
            centroid_depth = float(finite_depths.mean())
        else:
            depth_idx_min = cols.min()
            depth_idx_max = cols.max()
            depth_start = float(depth[depth_idx_min]) if depth_idx_min < len(depth) else float(depth_idx_min)
            depth_end = float(depth[depth_idx_max]) if depth_idx_max < len(depth) else float(depth_idx_max)
            centroid_depth = float(depth[int(cols.mean())]) if len(cols) > 0 else np.nan

        n_pixels = int(region.sum())
        area = n_pixels * abs(ping_res_s) * depth_res

        sv_values = Sv[region]
        sv_values = sv_values[np.isfinite(sv_values)]
        mean_sv = float(np.mean(sv_values)) if len(sv_values) > 0 else np.nan

        records.append({
            "school_id": i,
            "ping_start": ping_start,
            "ping_end": ping_end,
            "depth_start": depth_start,
            "depth_end": depth_end,
            "area": area,
            "mean_sv": mean_sv,
            "centroid_depth": centroid_depth,
        })

    df = pd.DataFrame(records)
    logger.info(f"识别到 {len(df)} 个鱼群")
    return df
