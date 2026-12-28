"""复核 Echoview 正散射网格的导出量等式，不从 RAW 重算。

在项目根目录运行：python -m scripts.audit_echoview_cells SV.csv 新报告目录
"""

import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.core.density import abc_integral
from src.core.utils import sv_to_linear


def audit_cells(source: Path) -> dict:
    payload = source.read_bytes()
    frame = pd.read_csv(io.BytesIO(payload), encoding="utf-8-sig")
    keys = ["Interval", "Layer"]
    columns = ["Good_samples", "Sv_mean", "Thickness_mean", "ABC", "NASC"]
    if frame[keys].isna().any().any() or frame.duplicated(keys).any():
        raise ValueError("Interval/Layer 不能为空或重复；请使用单次按网格导出的数据")
    counts = frame["Good_samples"].to_numpy(dtype=float)
    if not np.all(np.isfinite(counts) & (counts >= 0) & (counts == np.floor(counts))):
        raise ValueError("Good_samples 必须为非负整数")
    cells = frame.loc[counts > 0]
    if cells.empty:
        raise ValueError("没有可核验的正散射网格")
    if not np.isfinite(cells[columns].to_numpy(dtype=float)).all() or not (
        cells["Sv_mean"].between(-999, 999, inclusive="neither").all()
        and (cells[["Thickness_mean", "ABC", "NASC"]] > 0).all().all()
        and (cells[["Thickness_mean", "ABC", "NASC"]] < 9.9e37).all().all()
    ):
        raise ValueError("核验仅支持正散射有效格；请核查阈值零、特殊导出值及缺测")

    # 将原厂网格均值和平均厚度视作一个等效水层，检验本项目 ABC 的归一化。
    sv = sv_to_linear(cells["Sv_mean"].to_numpy()[:, None])
    thickness = cells["Thickness_mean"].to_numpy()[:, None]
    abc = abc_integral(sv, thickness, axis=1)
    nasc = cells["ABC"].to_numpy() * (4 * np.pi * 1852**2)

    def error_stats(calculated, field, unit):
        reference = cells[field].to_numpy()
        delta = np.abs(calculated - reference)
        return {
            "unit": unit, "max_absolute_error": float(delta.max()),
            "max_relative_error": float(np.max(delta / reference)),
        }

    return {
        "kind": "echoview_export_algebra_check",
        "source": str(source.resolve()), "source_sha256": hashlib.sha256(payload).hexdigest(),
        "export_settings": {
            k: cells[k].drop_duplicates().tolist() for k in (
                "Program_version", "Frequency", "Minimum_Sv_threshold_applied",
                "Maximum_Sv_threshold_applied", "Exclude_above_line_applied",
                "Exclude_below_line_applied", "Grid_reference_line",
            ) if k in cells
        },
        "cells_total": len(frame), "positive_cells_compared": len(cells),
        "zero_good_sample_cells_not_compared": len(frame) - len(cells),
        "abc_from_exported_mean_and_thickness": error_stats(abc, "ABC", "m2/m2"),
        "nasc_from_exported_abc": error_stats(nasc, "NASC", "m2/nmi2"),
        "method": "逐格调用 abc_integral(sv_to_linear(Sv_mean), Thickness_mean)；另以原厂 ABC × 4π × 1852² 复核 NASC。",
        "limits": "输入为同一原厂导出的汇总值，精度受导出小数位限制。不验证 RAW 校准、线、阈值、网格划分或两软件逐格重算等效。",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Echoview 按网格导出的单个 CSV")
    parser.add_argument("output_dir", type=Path, help="尚不存在的输出目录")
    args = parser.parse_args()
    report = audit_cells(args.source)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    destination = args.output_dir / "report.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                           encoding="utf-8")
    print(destination)


if __name__ == "__main__":
    main()
