"""固定 RAW 的独立方程核验；原厂公式复算不等于原厂导出。"""

import json
import struct
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from scripts.export_ek80_benchmark import export_benchmark
from src.core.acoustic import compute_sv, open_single_file


@pytest.mark.real_data
def test_cw_sv_from_original_four_sector_voltages(tmp_path):
    raw = Path(__file__).resolve().parents[1] / "raw_data/20250706SCSK-D20250706-T024009.raw"
    if not raw.is_file():
        pytest.skip("缺少固定 EK80 样本")
    dest = tmp_path / "project"
    export_benchmark(raw, dest)
    manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["raw"]["sha256"] == "5356fea27017e76cb4fddefe2124e5f0cd7ca4db4d156aa4d1bd1cec98f6618e"
    assert (manifest["waveform_mode"], manifest["encode_mode"]) == ("CW", "complex")
    cal, settings = manifest["calibration"], manifest["sampling"]
    samples = pd.read_csv(dest / "sv.csv")
    assert len(samples) == 33130
    c = cal["sound_speed"]
    gain = 10 ** (cal["gain_correction"] / 10)
    psi = 10 ** (cal["equivalent_beam_angle"] / 10)
    wavelength = c / cal["frequency_nominal"]
    zt, zr = cal["impedance_transducer"], cal["impedance_transceiver"]
    with raw.open("rb") as stream:
        for _, group in samples.groupby("ping_index", sort=True):
            # 此样本是四扇区 float32 I/Q。只读前十个 RAW3，跳过 XML、导航等报文。
            while True:
                size, = struct.unpack("<i", stream.read(4))
                assert 0 < size < 16 * 1024**2
                payload = stream.read(size)
                assert struct.unpack("<i", stream.read(4)) == (size,)
                if payload[:4] == b"RAW3":
                    break
            channel = payload[12:140].split(b"\0", 1)[0].decode("ascii")
            flags, _, offset, count = struct.unpack_from("<hhii", payload, 140)
            assert channel == manifest["channel_id"] and (flags, offset) == (0x0408, 0)
            assert len(payload) == 152 + count * 4 * 8
            ticks, = struct.unpack_from("<Q", payload, 4)
            utc_ns = (ticks - 116444736000000000) * 100
            # RAW 的 FILETIME 以 100 ns 计；按原厂 CSV 的毫秒分辨率核实 ping 身份。
            assert abs(pd.Timestamp(group.ping_time.iloc[0]).value - utc_ns) < 1_000_000
            idx = group.range_sample.to_numpy()
            iq = np.frombuffer(payload, "<c8", offset=152).reshape(count, 4)[idx]
            voltage = np.abs(iq.mean(axis=1, dtype=np.complex128))
            watts = (4 / 8) * voltage**2 * (1 + zt / zr)**2 / zt
            r = idx * c * settings["sample_interval"] / 2
            corrected = r - c * settings["transmit_duration_nominal"] / 4
            # v15 帮助：TVG 用发射时长；波束体积项用有效脉冲时长。
            estimate = (10 * np.log10(watts) + 20 * np.log10(corrected)
                        + 2 * cal["sound_absorption"] * corrected
                        - 10 * np.log10(settings["transmit_power"] * gain**2 * wavelength**2
                                        / (16 * np.pi**2))
                        - 10 * np.log10(c * cal["tau_effective"] * psi / 2)
                        - 2 * cal["sa_correction"])
            np.testing.assert_allclose(r, group.echo_range_m, rtol=0, atol=1e-10)
            np.testing.assert_allclose(estimate, group.sv_db, rtol=0, atol=1e-7)


@pytest.mark.real_data
def test_split_beam_power_datagrams_choose_power_calibration(tmp_path):
    """沿用仪器 XML/换能器几何，另造功率和角度记录，走真实读取与校准。"""
    raw = Path(__file__).resolve().parents[1] / "raw_data/20250706SCSK-D20250706-T024009.raw"
    if not raw.is_file():
        pytest.skip("缺少 EK80 仪器元数据样本")
    synthetic = tmp_path / "synthetic-power.raw"
    pings = 0
    with raw.open("rb") as src, synthetic.open("xb") as dst:
        while pings < 3:
            size, = struct.unpack("<i", src.read(4))
            assert 0 < size < 16 * 1024**2
            payload = src.read(size)
            assert struct.unpack("<i", src.read(4)) == (size,)
            if payload[:4] == b"RAW3":
                count, = struct.unpack_from("<i", payload, 148)
                assert struct.unpack_from("<H", payload, 140) == (0x0408,)
                header = bytearray(payload[:152])
                struct.pack_into("<H", header, 140, 3)
                payload = header + np.full(count, -4000, dtype="<i2").tobytes() + bytes(2 * count)
                pings += 1
            frame_size = struct.pack("<i", len(payload))
            dst.write(frame_size + payload + frame_size)
    config = {"processing": {"sonar_model": "EK80"}}
    ed = open_single_file(synthetic, config)
    assert ed["Sonar/Beam_group1"].beam_type.item() == 1
    sv = compute_sv(ed, config).Sv
    assert sv.attrs["encode_mode"] == "power"
    assert sv.sizes["ping_time"] == 3 and np.isfinite(sv.values).any()
