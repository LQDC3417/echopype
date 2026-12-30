"""数据导出模块：将处理结果保存为 netCDF / CSV / Excel"""

import logging
import os
import shutil
import tempfile
import warnings
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import xarray as xr

logger = logging.getLogger("fish_acoustics")

_SV_CSV_SIZE_WARN_MB = 100  # 超过此大小发出警告


@contextmanager
def _atomic_file_target(output_path: Path):
    """在目标同目录创建临时文件；写入成功后再原子替换，失败保留原文件。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.",
        suffix=f".tmp{output_path.suffix}",
        dir=output_path.parent,
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        yield tmp_path
        os.replace(tmp_path, output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def export_bottom_csv(ds_Sv: xr.Dataset, depths_m, output_path: str | Path) -> Path:
    """逐 ping 导出底线，保留无效点及其时间。"""
    from src.core.region import _echo_range_2d, depths_to_sample_indices

    times = ds_Sv["ping_time"].values
    samples = depths_to_sample_indices(_echo_range_2d(ds_Sv, len(times)), depths_m, interpolate=True)
    frame = pd.DataFrame({
        "ping_idx": range(len(times)), "ping_time": times,
        "depth_m": depths_m, "sample_idx": samples,
    })
    output_path = Path(output_path)
    with _atomic_file_target(output_path) as tmp_path:
        frame.to_csv(tmp_path, index=False, na_rep="NaN", encoding="utf-8")
    return output_path


def export_to_netcdf(ds_Sv: xr.Dataset, output_path: str | Path) -> Path:
    """将 Sv 数据集导出为 netCDF 文件。

    Parameters
    ----------
    ds_Sv : xr.Dataset
        包含 Sv、Sv_corrected、depth 等变量的数据集
    output_path : str or Path
        输出文件路径（.nc）

    Returns
    -------
    Path
        实际写入的文件路径
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 选择要导出的变量（排除过大的中间变量）
    export_vars = []
    for var in ds_Sv.data_vars:
        if var in ("Sv", "Sv_corrected", "depth", "echo_range", "bottom_depth", "latitude", "longitude", "frequency_nominal", "source_file"):
            export_vars.append(var)

    ds_export = (ds_Sv[export_vars] if export_vars else ds_Sv).copy(deep=False)
    # echopype 的可选去噪属性可能为 None，netCDF 不支持空属性。
    ds_export.attrs = {k: v for k, v in ds_export.attrs.items() if v is not None}
    for name in ds_export.variables:
        ds_export[name].attrs = {k: v for k, v in ds_export[name].attrs.items() if v is not None}
    with _atomic_file_target(output_path) as tmp_path:
        ds_export.to_netcdf(tmp_path, engine="h5netcdf")
    logger.info(f"已导出 netCDF: {output_path} ({output_path.stat().st_size / 1024:.0f} KB)")
    return output_path


def export_to_zarr(
    ds_Sv: xr.Dataset,
    output_path: str | Path,
    overwrite: bool = False,
) -> Path:
    """将 Sv 数据集导出为 Zarr 格式（云优化）。

    Parameters
    ----------
    ds_Sv : xr.Dataset
    output_path : str or Path
        输出目录路径（.zarr）
    overwrite : bool
        是否显式覆盖已有目录。

    Returns
    -------
    Path
    """
    output_path = Path(output_path)
    if output_path.exists() and not overwrite:
        raise FileExistsError(f"输出路径已存在：{output_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(
        tempfile.mkdtemp(
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            dir=output_path.parent,
        )
    )
    tmp_dir.rmdir()
    try:
        ds_Sv.to_zarr(tmp_dir, consolidated=False)
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    if output_path.exists():
        backup_dir = Path(
            tempfile.mkdtemp(
                prefix=f".{output_path.name}.",
                suffix=".bak",
                dir=output_path.parent,
            )
        )
        backup_dir.rmdir()
        try:
            output_path.rename(backup_dir)
            try:
                tmp_dir.rename(output_path)
            except Exception:
                backup_dir.rename(output_path)
                raise
        except Exception:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise
        shutil.rmtree(backup_dir, ignore_errors=True)
    else:
        try:
            tmp_dir.rename(output_path)
        except Exception:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise

    logger.info(f"已导出 Zarr: {output_path}")
    return output_path


def export_schools_to_csv(schools_df: pd.DataFrame, output_path: str | Path) -> Path:
    """将鱼群清单导出为 CSV。

    Parameters
    ----------
    schools_df : pd.DataFrame
    output_path : str or Path

    Returns
    -------
    Path
    """
    output_path = Path(output_path)
    with _atomic_file_target(output_path) as tmp_path:
        schools_df.to_csv(tmp_path, index=False, encoding="utf-8-sig")
    logger.info(f"已导出鱼群清单: {output_path}")
    return output_path


def export_density_to_csv(density_df: pd.DataFrame, output_path: str | Path) -> Path:
    """将密度估算结果导出为 CSV。

    Parameters
    ----------
    density_df : pd.DataFrame
    output_path : str or Path

    Returns
    -------
    Path
    """
    output_path = Path(output_path)
    with _atomic_file_target(output_path) as tmp_path:
        density_df.to_csv(tmp_path, index=False, encoding="utf-8-sig")
    logger.info(f"已导出密度结果: {output_path}")
    return output_path


def export_real_sed_to_csv(sed_df: pd.DataFrame, output_path: str | Path) -> Path:
    """将 Real SED 逐目标或网格统计结果原子导出为 CSV。"""
    output_path = Path(output_path)
    with _atomic_file_target(output_path) as tmp_path:
        sed_df.to_csv(tmp_path, index=False, encoding="utf-8-sig")
    logger.info(f"已导出 Real SED 结果: {output_path}")
    return output_path


def export_sv_to_csv(ds_Sv: xr.Dataset, output_path: str | Path) -> Path:
    """将 Sv 数据导出为 CSV（长格式：ping_time, depth, Sv）。

    大数据集会发出警告（超过 _SV_CSV_SIZE_WARN_MB）。

    Parameters
    ----------
    ds_Sv : xr.Dataset
    output_path : str or Path

    Returns
    -------
    Path
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    var = "Sv_corrected" if "Sv_corrected" in ds_Sv else "Sv"
    sv = ds_Sv[var]
    if "channel" in sv.dims and "channel" not in ds_Sv.coords:
        raise ValueError("多通道 Sv 导出缺少 channel 身份坐标")
    est_rows = sv.size
    est_mb = est_rows * 20 / (1024 * 1024)  # 粗估每行 ~20 bytes
    if est_mb > _SV_CSV_SIZE_WARN_MB:
        warnings.warn(
            f"Sv CSV 导出预估 {est_mb:.0f} MB（{est_rows:,} 行），建议改用 netCDF 格式",
            stacklevel=2,
        )

    df = sv.to_dataframe(name=var).reset_index()
    # 把常以 Dataset data variable 保存的导航与距离字段按 Sv 维度对齐。
    aligned_names = (
        "depth", "echo_range", "frequency_nominal", "latitude", "longitude", "source_file"
    )
    for name in aligned_names:
        if name not in ds_Sv or name in df.columns:
            continue
        value = ds_Sv[name]
        if not set(value.dims).issubset(sv.dims):
            raise ValueError(
                f"变量 {name} 的维度 {value.dims} 无法与 Sv 维度 {sv.dims} 对齐"
            )
        broadcast, _ = xr.broadcast(value, sv)
        broadcast = broadcast.transpose(*sv.dims)
        if broadcast.shape != sv.shape:
            raise ValueError(f"变量 {name} 广播后形状与 Sv 不一致")
        df[name] = broadcast.values.reshape(-1)
    df["sv_variable"] = var
    with _atomic_file_target(output_path) as tmp_path:
        df.to_csv(tmp_path, index=False, encoding="utf-8-sig")
    logger.info(f"已导出 Sv CSV: {output_path} ({output_path.stat().st_size / 1024 / 1024:.1f} MB)")
    return output_path


def export_to_excel(
    schools_df: pd.DataFrame | None,
    density_df: pd.DataFrame | None,
    output_path: str | Path,
    sed_targets_df: pd.DataFrame | None = None,
    sed_grid_df: pd.DataFrame | None = None,
) -> Path:
    """将鱼群、密度和 Real SED 结果导出为 Excel（多 sheet）。

    Parameters
    ----------
    schools_df : pd.DataFrame or None
    density_df : pd.DataFrame or None
    output_path : str or Path
    sed_targets_df : pd.DataFrame or None
    sed_grid_df : pd.DataFrame or None

    Returns
    -------
    Path
    """
    output_path = Path(output_path)
    with _atomic_file_target(output_path) as tmp_path, pd.ExcelWriter(tmp_path, engine="openpyxl") as writer:
        has_results = False
        if schools_df is not None and not schools_df.empty:
            schools_df.to_excel(writer, sheet_name="鱼群", index=False)
            has_results = True
        if density_df is not None and not density_df.empty:
            density_df.to_excel(writer, sheet_name="密度", index=False)
            has_results = True
        if sed_targets_df is not None and not sed_targets_df.empty:
            sed_targets_df.to_excel(writer, sheet_name="单体目标", index=False)
            has_results = True
        if sed_grid_df is not None and not sed_grid_df.empty:
            sed_grid_df.to_excel(writer, sheet_name="SED网格", index=False)
            has_results = True
        if not has_results:
            pd.DataFrame({"说明": ["当前没有鱼群或积分结果"]}).to_excel(
                writer, sheet_name="说明", index=False
            )

    logger.info(f"已导出 Excel: {output_path}")
    return output_path


def export_all(
    ds_Sv: xr.Dataset,
    schools_df: pd.DataFrame | None,
    density_df: pd.DataFrame | None,
    output_dir: str | Path,
    formats: list[str] | None = None,
    overwrite: bool = False,
) -> list[Path]:
    """批量导出所有结果。

    Parameters
    ----------
    ds_Sv : xr.Dataset
    schools_df : pd.DataFrame or None
    density_df : pd.DataFrame or None
    output_dir : str or Path
    formats : list[str], optional
        导出格式，默认 ["netcdf", "csv"]

    Returns
    -------
    list[Path]
        所有导出文件路径
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if formats is None:
        formats = ["netcdf", "csv"]

    exported = []

    if "netcdf" in formats:
        p = export_to_netcdf(ds_Sv, output_dir / "sv_data.nc")
        exported.append(p)

    if "zarr" in formats:
        p = export_to_zarr(ds_Sv, output_dir / "sv_data.zarr", overwrite=overwrite)
        exported.append(p)

    if "csv" in formats:
        p = export_sv_to_csv(ds_Sv, output_dir / "sv_data.csv")
        exported.append(p)

    if schools_df is not None and not schools_df.empty:
        p = export_schools_to_csv(schools_df, output_dir / "schools.csv")
        exported.append(p)

    if density_df is not None and not density_df.empty:
        p = export_density_to_csv(density_df, output_dir / "density.csv")
        exported.append(p)

    if "excel" in formats:
        p = export_to_excel(schools_df, density_df, output_dir / "results.xlsx")
        exported.append(p)

    logger.info(f"批量导出完成: {len(exported)} 个文件 → {output_dir}")
    return exported
