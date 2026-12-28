"""对照单 RAW、单通道的 Echoview 原始 Sv 或固定深度网格积分导出。"""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _sample_report(local, path):
    if not path.name.lower().endswith(".sv.csv"):
        raise ValueError("请选择 Sv 的 Values to CSV 导出（*.sv.csv）")
    if local.duplicated(["ping_index", "range_sample"]).any():
        raise ValueError("项目基准包含重复的样本")
    groups = {ping: group for ping, group in local.groupby("ping_index")}
    seen = set()
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = [s.strip().lower() for s in next(reader, [])]
        required = {"ping_index", "ping_date", "ping_time", "ping_milliseconds", "range_start",
                    "range_stop", "depth_start", "depth_stop", "sample_count"}
        if not required.issubset(header):
            raise ValueError("Sv 导出缺列：" + str(sorted(required - set(header))))
        start = header.index("sample_count") + 1
        for row in reader:
            if not row:
                continue
            meta = dict(zip(header[:start], row[:start], strict=True))
            ping = int(meta["ping_index"])
            if ping not in groups:
                continue
            if ping in seen:
                raise ValueError(f"重复 Ping_index：{ping}")
            seen.add(ping)
            group = groups[ping]
            count = int(meta["sample_count"])
            values = row[start:]
            if values and not values[-1].strip():
                values.pop()
            if count != len(values) or count < 1:
                raise ValueError(f"ping {ping} 的样本数与 Sample_count 不符")
            indices = group.range_sample.to_numpy()
            if indices.min() < 0 or indices.max() >= count:
                raise ValueError(f"ping {ping} 样本索引越界；请导出完整水柱")
            stamp = pd.to_datetime(meta["ping_date"].strip() + " " + meta["ping_time"].strip(),
                                   utc=True) + pd.Timedelta(milliseconds=float(meta["ping_milliseconds"]))
            time_delta = (pd.to_datetime(group.ping_time, utc=True) - stamp).abs()
            if time_delta.max() >= pd.Timedelta(milliseconds=1):
                raise ValueError(f"ping {ping} 与项目 UTC 时间相差至少 1 ms")
            aligned = np.ones(len(indices), dtype=bool)
            offsets = {}
            for axis, column in (("range", "echo_range_m"), ("depth", "depth_m")):
                top, end = (float(meta[axis + suffix]) for suffix in ("_start", "_stop"))
                step = (end - top) / count
                if not np.isfinite(step) or step <= 0:
                    raise ValueError(f"ping {ping} 不支持的 {axis} 坐标")
                delta = group[column].to_numpy() - (top + (indices + 0.5) * step)
                offsets[axis] = float(np.max(np.abs(delta)))
                # 同时限制绝对误差和样本间距比例，避免错位一个样本仍参与比较。
                aligned &= np.isfinite(delta) & (np.abs(delta) <= min(1e-4, step / 4))
            ref = np.asarray(values, dtype=float)[indices]
            sv = group.sv_db.to_numpy()
            if not np.isfinite(ref).all():
                raise ValueError(f"ping {ping} 参考表包含非有限数值")
            missing = ref == -9.9e37
            # 原始未阈值化样本中出现阈值或区域哨兵，不能算作普通 dB 差。
            excluded = np.isin(ref, [-999., 999., 9.9e37])
            valid = aligned & ~missing & ~excluded & np.isfinite(sv)
            delta = sv[valid] - ref[valid]
            rows.append({
                "ping_index": ping, "samples": len(indices), "geometry_mismatch": int((~aligned).sum()),
                "max_range_offset_m": offsets["range"], "max_depth_offset_m": offsets["depth"],
                "value_state_mismatch": int((aligned & ((np.isnan(sv) != missing) | excluded)).sum()),
                "compared": len(delta), "outside_0.01_db": int((np.abs(delta) > .01).sum()),
                "mean_signed_db": float(delta.mean()) if len(delta) else None,
                "max_abs_db": float(np.abs(delta).max()) if len(delta) else None,
            })
    if seen != groups.keys():
        raise ValueError(f"参考表缺少 ping：{sorted(groups.keys() - seen)}")
    ok = any(r["compared"] for r in rows) and not any(
        r["geometry_mismatch"] or r["value_state_mismatch"] or r["outside_0.01_db"] for r in rows
    )
    return {"within_screening_limits": ok, "pings": rows}


def _cell_report(local, path, manifest):
    cols = ["Ping_S", "Ping_E", "Layer_depth_min", "Layer_depth_max",
            "Date_S", "Time_S", "Date_E", "Time_E",
            "Sv_mean", "ABC", "Good_samples", "Program_version", "Frequency", "Alpha",
            "Minimum_Sv_threshold_applied", "Minimum_integration_threshold",
            "Maximum_Sv_threshold_applied", "Maximum_integration_threshold",
            "Exclude_above_line_applied", "Exclude_below_line_applied"]
    ref = pd.read_csv(path, usecols=cols, encoding="utf-8-sig")
    keys = ["ping_start", "ping_end", "depth_start", "depth_end"]
    ref = ref.rename(columns=dict(zip(cols[:4], keys)))
    # Echoview 的 Ping_E 是最后一个 ping，项目的 ping_end 是右开端点。
    ref["ping_end"] += 1
    match = local.merge(ref, on=keys, how="left", validate="one_to_one", indicator=True)
    if (match["_merge"] != "both").any():
        raise ValueError("未找到全部同 ping 范围、同深度边界的参考网格；不按行号配对")
    if set(match.Program_version) != {"15.0.249.0"}:
        raise ValueError("积分表 Program_version 与本轮目标版本不同")
    window = manifest["window"]
    times = pd.to_datetime(window["ping_times_utc"], utc=True)
    for suffix, indices in (("S", match.ping_start), ("E", match.ping_end - 1)):
        stamp = pd.to_datetime(match["Date_" + suffix].astype(str).str.strip() + " "
                               + match["Time_" + suffix].astype(str).str.strip(), utc=True)
        delta = (stamp - times[indices - window["ping_index_start"]]).abs()
        if stamp.isna().any() or (delta >= pd.Timedelta(milliseconds=1)).any():
            raise ValueError(f"参考积分的 {suffix} 端点时间与同序号 ping 不一致")
    settings = manifest["effective_settings"]["integration"]
    cal = manifest["calibration"]
    expected = {"Minimum_Sv_threshold_applied": 1, "Maximum_Sv_threshold_applied": 1,
                "Minimum_integration_threshold": settings["min_threshold"],
                "Maximum_integration_threshold": settings["max_threshold"],
                "Exclude_above_line_applied": 0, "Exclude_below_line_applied": 0,
                "Frequency": cal["frequency_nominal"] / 1000, "Alpha": cal["sound_absorption"]}
    for field, value in expected.items():
        # 原厂导出的 Alpha 通常保留 6 位小数。
        if not np.allclose(match[field], value, rtol=0, atol=5.1e-7 if field == "Alpha" else 1e-9):
            raise ValueError(f"参考积分条件不同：{field}，期望 {value}")
    rows = []
    for row in match.itertuples(index=False):
        result = {k: getattr(row, k) for k in keys}
        result["n_good_delta"] = row.n_good - row.Good_samples
        ok = result["n_good_delta"] == 0
        for metric, a, b in (("sv_db", row.mean_Sv, row.Sv_mean), ("abc", row.abc, row.ABC)):
            if not np.isfinite(b):
                raise ValueError(f"参考积分 {metric} 含空白或非有限值")
            if b == -9.9e37 or not np.isfinite(a):
                result["delta_" + metric] = None
                ok = ok and b == -9.9e37 and np.isnan(a)
            else:
                result["delta_" + metric] = a - b
                limit = .01 if metric == "sv_db" else .01 * abs(b)
                ok = ok and abs(a - b) <= limit
        result["within_screening_limits"] = bool(ok)
        rows.append(result)
    return {"within_screening_limits": bool(rows) and any(r.n_good > 0 for r in match.itertuples())
            and all(r["within_screening_limits"] for r in rows), "cells": rows}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("benchmark", type=Path)
    p.add_argument("--reference-raw", required=True, type=Path, help="生成参考表时所用的 RAW")
    p.add_argument("--reference-channel", required=True, help="参考 Sv 变量对应的原始通道标识")
    p.add_argument("--sv", type=Path, help="完整水柱、无阈值、无排除线的 *.sv.csv")
    p.add_argument("--cells", type=Path, help="相同阈值及固定深度网格的按单元积分 CSV")
    p.add_argument("--out", required=True, type=Path, help="新建 JSON 报告，不覆盖文件")
    args = p.parse_args(argv)
    if not args.sv and not args.cells:
        p.error("需要至少一种 Echoview 导出：--sv 或 --cells")
    manifest = json.loads((args.benchmark / "manifest.json").read_text(encoding="utf-8-sig"))
    digest = _digest(args.reference_raw)
    if digest != manifest["raw"]["sha256"].lower() or args.reference_channel != manifest["channel_id"]:
        p.error("参考 RAW 哈希或通道与项目基准不一致")
    report = {"raw_sha256": digest, "declared_channel": args.reference_channel,
              "difference": "Fish Acoustics minus Echoview", "checks": {}}
    for name, external, func, table in (("sv", args.sv, _sample_report, "sv.csv"),
                                         ("cells", args.cells, _cell_report, "integration.csv")):
        if external:
            source = args.benchmark / table
            local_hash = _digest(source)
            if local_hash != manifest["sha256"][table]:
                p.error(f"本地 {table} 文件与清单哈希不符")
            local = pd.read_csv(source)
            if len(local) != manifest["row_count"][table] or not len(local):
                p.error(f"本地 {table} 行数与清单不符或为空")
            result = func(local, external, manifest) if name == "cells" else func(local, external)
            report["checks"][name] = {**result, "reference": str(external.resolve()),
                                      "reference_sha256": _digest(external), "local_sha256": local_hash}
    payload = json.dumps(report, indent=2, allow_nan=False, ensure_ascii=False)
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(payload + "\n")
    return 0 if all(c["within_screening_limits"] for c in report["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
