"""导出单通道 EK80 固定窗口，供外部软件按同一 RAW 对照。

项目根目录运行：python -m scripts.export_ek80_benchmark <文件.raw> <新输出目录>
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.core.acoustic import compute_sv, open_single_file
from src.core.integration import create_integration_grid, integrate
from src.core.provenance import execution_metadata

PING_COUNT = 10
DEPTH_MIN, DEPTH_MAX = 2., 12.
GRID = {"esu_size": 5, "layer_width": 2.}
THRESHOLDS = {"min_threshold": -70., "max_threshold": 0., "ts_default_db": -30.}


def _setting_values(ds, names):
    """常量记一个值；逐 ping 变化的参数保留顺序，缺失值记 null。"""
    values = {}
    for name in names:
        if name not in ds:
            continue
        var = ds[name]
        if not set(var.dims) <= {"ping_time"}:
            raise ValueError(f"校准参数 {name} 的维度 {var.dims} 超出本基准范围")
        rows = [
            None if pd.isna(value) else value for value in np.asarray(var).ravel().tolist()
        ]
        values[name] = rows[0] if len(set(rows)) == 1 else rows
    return values


def export_benchmark(raw_path: Path, output: Path) -> None:
    """只导出前 10 个校准 ping；原始文件不变、旧输出不覆盖。"""
    if output.exists():
        raise FileExistsError(f"请指定新的基准输出目录：{output}")
    raw_path = raw_path.resolve(strict=True)
    before = raw_path.stat()
    config = {"processing": {"sonar_model": "EK80"}}
    ed = open_single_file(raw_path, config)
    beam = ed["Sonar/Beam_group1"]
    if beam.sizes.get("channel") != 1 or beam.sizes.get("ping_time", 0) < PING_COUNT:
        raise ValueError("此基准要求单通道 EK80 RAW，且至少包含 10 个 ping")
    ds = compute_sv(ed, config)
    if ds.sizes.get("channel") != 1 or ds.sizes.get("ping_time", 0) < PING_COUNT:
        raise ValueError("校准后的通道数或 ping 数不满足固定窗口要求")
    window = ds.isel(channel=0, ping_time=slice(0, PING_COUNT))
    channel = str(window.channel.item())
    if channel != str(beam.channel.values[0]):
        raise ValueError("校准结果与原始数据通道不匹配")
    beam = beam.sel(channel=window.channel, ping_time=window.ping_time)
    times = np.asarray(window.ping_time, dtype="datetime64[ns]")
    if np.isnat(times).any() or not np.all(times[1:] > times[:-1]):
        raise ValueError("基准窗口的 ping 时间缺失或未严格递增")
    utc = np.datetime_as_string(times, unit="ns", timezone="UTC")
    # 显式选择原始 Sv，窗口内的低阈值样本及缺测样本均保留在逐样本表。
    source = window[["Sv", "depth", "echo_range"]]
    sv = source.Sv.transpose("ping_time", "range_sample")
    depth = source.depth.broadcast_like(sv).transpose(*sv.dims).values
    ranges = source.echo_range.broadcast_like(sv).transpose(*sv.dims).values
    p, s = np.nonzero((depth >= DEPTH_MIN) & (depth <= DEPTH_MAX))
    if not np.isfinite(sv.values[p, s]).any():
        raise ValueError("2–12 m 窗口没有可用于对照的原始 Sv")
    samples = pd.DataFrame({
        "ping_index": p, "ping_time": utc[p], "range_sample": sv.range_sample.values[s],
        "echo_range_m": ranges[p, s], "depth_m": depth[p, s], "sv_db": sv.values[p, s],
    })
    grid = create_integration_grid(
        source, **GRID, surface_depth_m=DEPTH_MIN, max_depth_m=DEPTH_MAX,
    )
    result = integrate(source, grid, **THRESHOLDS, exclude_below_bottom=False)
    cells = result.to_dataframe()
    cells["n_total"] = result.n_total.ravel()
    cells["n_excluded"] = result.n_excluded.ravel()
    metadata = execution_metadata(
        config, channel_id=channel, raw_paths=[raw_path], noise_enabled=False,
        surface_depth_m=DEPTH_MIN, max_depth_m=DEPTH_MAX,
        integration_settings={**GRID, **THRESHOLDS, "esu_type": "pings", "exclude_below_bottom": False},
    )
    after = raw_path.stat()
    if (not metadata["inputs"][0].get("stable_during_hash")
            or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns)):
        raise ValueError("读取或计算 SHA256 期间 RAW 有变化，无法生成可靠基准")
    metadata.update({
        "kind": "fish_acoustics_raw_sv_benchmark",
        "raw": metadata.pop("inputs")[0],
        "external_reference": False,
        "waveform_mode": sv.attrs["waveform_mode"], "encode_mode": sv.attrs["encode_mode"],
        "window": {
            "source_ping_count": ds.sizes["ping_time"], "ping_index_start": 0,
            "ping_index_end_exclusive": PING_COUNT, "ping_times_utc": utc.tolist(),
            "sample_index_base": 0, "samples_per_ping_in_window": np.bincount(p, minlength=PING_COUNT).tolist(),
            "depth_min_m": DEPTH_MIN, "depth_max_m": DEPTH_MAX,
            "layer_edges_m": [*grid.depth_start.tolist(), float(grid.depth_end[-1])],
            "layer_bounds": "[start,end); last layer includes end",
            "interval_edges_zero_based_pings": [*grid.ping_start.tolist(), int(grid.ping_end[-1])],
            "interval_bounds": "[start,end)",
        },
        "sampling": _setting_values(beam, (
            "sample_interval", "transmit_duration_nominal", "transmit_power", "beam_type",
        )),
        "platform": _setting_values(ed["Platform"].sel(channel=window.channel), (
            "transducer_offset_x", "transducer_offset_y", "transducer_offset_z",
        )),
        "calibration": _setting_values(window, (
            "frequency_nominal", "gain_correction", "sa_correction", "sound_speed",
            "sound_absorption", "formula_absorption", "formula_sound_speed", "temperature",
            "salinity", "pressure", "pH", "equivalent_beam_angle", "tau_effective",
            "impedance_transducer", "impedance_transceiver", "receiver_sampling_frequency",
            "beamwidth_alongship", "beamwidth_athwartship", "angle_offset_alongship",
            "angle_offset_athwartship", "angle_sensitivity_alongship", "angle_sensitivity_athwartship",
            "water_level",
        )),
        "units": {
            "sample_interval": "s", "transmit_duration_nominal": "s", "transmit_power": "W",
            "frequency_nominal": "Hz", "gain_correction": "dB", "sa_correction": "dB",
            "sound_speed": "m/s", "sound_absorption": "dB/m", "equivalent_beam_angle": "dB re 1 sr",
            "depth_m": "m", "echo_range_m": "m", "sv_db": "dB re 1 m^-1",
            "abc": "m^2/m^2", "density_ind_ha": "ind/ha",
        },
        "missing_csv_value": "empty field",
        "row_count": {"sv.csv": len(samples), "integration.csv": len(cells)},
    })
    output.mkdir(parents=True, exist_ok=False)
    for frame, name in ((samples, "sv.csv"), (cells, "integration.csv")):
        frame.to_csv(output / name, index=False, encoding="utf-8-sig", float_format="%.17g")
    metadata["sha256"] = {}
    for path in (output / "sv.csv", output / "integration.csv", Path(__file__),
                 Path(__file__).resolve().parents[1] / "src/core/acoustic.py"):
        with path.open("rb") as handle:
            metadata["sha256"][path.name] = hashlib.file_digest(handle, "sha256").hexdigest()
    (output / "manifest.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_file", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    export_benchmark(args.raw_file, args.output_dir)
