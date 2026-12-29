"""两块声图共用的光标坐标。仅在数据切换时解析 xarray 维度。"""

import numpy as np


def coordinate_array(coord, *, depth=False):
    if coord is None:
        return None
    try:
        if hasattr(coord, "dims"):
            if "channel" in coord.dims:
                coord = coord.isel(channel=0)
            if depth:
                if "ping_time" in coord.dims:
                    coord = coord.transpose("ping_time", "range_sample")
                elif coord.dims != ("range_sample",):
                    return None
            elif coord.dims != ("ping_time",):
                return None
        values = np.asarray(coord)
        if depth and values.dtype.kind not in "fiu":
            return None
        if values.ndim == 1 or (depth and values.ndim == 2):
            return values
    except (IndexError, TypeError, ValueError, OSError):
        return None


def depth_at(values, ping, sample):
    if values is None or not 0 <= sample < values.shape[-1]:
        return np.nan
    if values.ndim == 1:
        return float(values[sample])
    return float(values[ping, sample]) if 0 <= ping < len(values) else np.nan


class CursorCoordinates:
    def __init__(self, ds):
        self.dataset = ds
        self.size = ds.sizes.get("ping_time", 0) if ds is not None else 0
        self.times = self.depth = self.lat = self.lon = None
        if ds is not None:
            self.times = coordinate_array(ds.coords.get("ping_time"))
            for key in ("depth", "echo_range"):
                self.depth = coordinate_array(ds.get(key), depth=True)
                if self.depth is not None:
                    break
            self.lat = coordinate_array(ds.get("latitude"))
            self.lon = coordinate_array(ds.get("longitude"))

    def gps(self, ping):
        if (
            self.lat is not None
            and self.lon is not None
            and 0 <= ping < min(len(self.lat), len(self.lon))
        ):
            try:
                lat, lon = float(self.lat[ping]), float(self.lon[ping])
                if np.isfinite(lat) and np.isfinite(lon):
                    return lat, lon
            except (ValueError, TypeError):
                pass
        return None, None


class TargetGrid:
    """把原文件的距离和脉宽映射到 merge_aligned 的公共距离网格。"""

    def __init__(self, ds):
        self.grid = None
        if ds is not None and "source_sample_spacing_m" in ds and "echo_range" in ds:
            self.steps = ds.source_sample_spacing_m.values
            grid = ds.echo_range
            if not grid.size:
                return
            self.grid = grid.isel(channel=0, ping_time=0, missing_dims="ignore").values

    def map_samples(self, frame, pings, samples):
        if self.grid is None or len(self.grid) < 2 or "range_m" not in frame:
            return samples, 1.0
        ranges = frame["range_m"].to_numpy(dtype=float, na_value=np.nan)
        valid = np.isfinite(ranges) & (pings >= 0) & (pings < len(self.steps))
        mapped = samples.copy()
        mapped[valid] = np.interp(
            ranges[valid], self.grid, np.arange(len(self.grid)), left=np.nan, right=np.nan
        )
        # 公共网格重采样时为等距。相同非等距网格保留原始采样宽度。
        ratio = np.ones_like(samples, dtype=float)
        if np.allclose(np.diff(self.grid), self.grid[1] - self.grid[0]):
            ratio[valid] = self.steps[pings[valid].astype(int)] / (self.grid[1] - self.grid[0])
            ratio[~np.isfinite(ratio) | (ratio <= 0)] = 1.0
        return mapped, ratio
