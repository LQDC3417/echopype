import math

import pytest

from scripts.audit_echoview_cells import audit_cells


def test_cell_audit_detects_wrong_abc_and_counts_omitted_cells(tmp_path):
    # -40 dB 的 2 m 水层应为 2e-4，故意给出加倍的原厂 ABC。
    source = tmp_path / "SV.csv"
    source.write_text(
        "Interval,Layer,Good_samples,Sv_mean,Thickness_mean,ABC,NASC\n"
        f"1,1,2,-40,2,0.0004,{0.0004 * 4 * math.pi * 1852 ** 2}\n"
        "2,1,0,-9.9e37,-9.9e37,-9.9e37,-9.9e37\n",
        encoding="utf-8",
    )

    report = audit_cells(source)

    assert report["positive_cells_compared"] == report["zero_good_sample_cells_not_compared"] == 1
    assert report["abc_from_exported_mean_and_thickness"]["max_relative_error"] == pytest.approx(.5)
    assert report["nasc_from_exported_abc"]["max_relative_error"] == pytest.approx(0)
