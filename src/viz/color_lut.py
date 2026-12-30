"""Sv 和 TS 共用的 8 位色表。"""

from functools import lru_cache

import numpy as np
from matplotlib import colormaps


@lru_cache(maxsize=16)
def color_lut(name):
    return colormaps[name](np.linspace(0, 1, 256), bytes=True)


def color_indices(values, low, high):
    # 与 matplotlib 一样按 256 个区间取整，最大值归入最后一档。
    scaled = (values - low) / (high - low or 1.0)
    scaled *= 256
    np.clip(scaled, 0, 255, out=scaled)
    with np.errstate(invalid="ignore"):
        return scaled.astype(np.uint8)
