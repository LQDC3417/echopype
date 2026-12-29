"""后台处理工作线程（增强版）

功能增强：
- MergeFilesWorker: 多文件合并加载（按时间顺序拼接 echogram）
- IntegrationWorker 支持 pings/distance EDSU 与 ABC 积分
- 改进错误处理，提供更友好的错误信息
- 添加进度百分比信号
- 支持取消操作
"""

import logging
import traceback
from copy import deepcopy
from dataclasses import dataclass
from src.gui.i18n import T
from pathlib import Path

import numpy as np
import pandas as pd
from PySide6.QtCore import QThread, Signal

from src.core.processing import (
    apply_manual_mask as apply_manual_mask,
    merge_region_noise_result as merge_region_noise_result,
    remove_noise,
)

logger = logging.getLogger(__name__)


def guard_line_result(host, finished):
    """绑定任务启动时的通道和线版本，切回同名通道时也要识别模型替换。"""
    manager = getattr(host, "line_manager", None)
    revision = getattr(manager, "revision", None)
    if revision is None:
        return finished
    channel = getattr(host, "_current_channel", None)

    def accept(result):
        current_channel = getattr(host, "_current_channel", None)
        current_manager = getattr(host, "line_manager", None)
        current_revision = getattr(current_manager, "revision", None)
        if (
            current_channel != channel
            or current_manager is not manager
            or current_revision != revision
        ):
            logger.warning(
                "Discarding stale result: expected channel=%r revision=%s, "
                "current channel=%r revision=%s, manager replaced=%s",
                channel, revision, current_channel, current_revision,
                current_manager is not manager,
            )
            host._run_all_chain = False
            host.statusbar.hide_progress()
            host._report_step_result(T("line_stale"))
            return
        finished(result)

    return accept


@dataclass(frozen=True)
class FileFailure:
    """单个 raw 文件失败信息。"""

    path: str
    stage: str
    error: str
    traceback: str


@dataclass(frozen=True)
class MergeResult:
    """多文件导入结果及部分失败报告。"""

    dataset: object
    loaded_files: tuple[str, ...]
    failed_files: tuple[FileFailure, ...]
    loaded_paths: tuple[Path, ...] = ()


@dataclass(frozen=True)
class BottomDetectionResult:
    """底线检测结果及有效点统计。"""

    indices: object
    valid_count: int
    total_count: int
    method: str


@dataclass(frozen=True)
class MultiFileSedResult:
    """逐 raw SED 的合并结果及单文件失败信息。"""

    targets_df: object
    grid_df: object
    failed_files: tuple[FileFailure, ...]
class ReplayProjectWorker(QThread):
    """在后台重算保存快照，保持当前工作台数据不变。"""
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, project_path, output_dir):
        super().__init__()
        self.project_path = project_path
        self.output_dir = output_dir

    def run(self):
        from src.core.replay import replay_project
        try:
            self.finished.emit(replay_project(self.project_path, self.output_dir, self.progress.emit))
        except Exception:
            self.error.emit(traceback.format_exc())


class LoadFileWorker(QThread):
    """加载 raw 文件"""
    finished = Signal(object)  # EchoData
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, raw_file: Path, config: dict):
        super().__init__()
        self.raw_file = raw_file
        self.config = deepcopy(config)

    def run(self):
        try:
            from src.core.acoustic import open_single_file
            self.progress.emit(f"{self.raw_file.name}")
            echodata = open_single_file(self.raw_file, self.config)
            self.finished.emit(echodata)
        except Exception:
            self.error.emit(traceback.format_exc())


class ComputeSvWorker(QThread):
    """计算 Sv"""
    finished = Signal(object)  # xr.Dataset
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, echodata, config: dict):
        super().__init__()
        self.echodata = echodata
        self.config = deepcopy(config)

    def run(self):
        try:
            from src.core.acoustic import compute_sv
            self.progress.emit(T("msg_computing_sv"))
            ds_Sv = compute_sv(self.echodata, self.config)
            self.finished.emit(ds_Sv)
        except Exception:
            self.error.emit(traceback.format_exc())


class VerifyProjectRawWorker(QThread):
    """逐文件校验原录音，避免在界面线程读取大文件。"""

    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)
    progress_num = Signal(int, int)

    def __init__(self, project):
        super().__init__()
        self.project = project

    def _report_progress(self, cur, total, name):
        if self.isInterruptionRequested():
            raise InterruptedError
        self.progress.emit(T("msg_verifying_raw", cur=cur, total=total, name=name))
        self.progress_num.emit(cur - 1, total)

    def run(self):
        if self.isInterruptionRequested():
            return
        try:
            result = self.project.classify_raw_files(self._report_progress)
            if not self.isInterruptionRequested():
                total = len(self.project.raw_files)
                self.progress_num.emit(total, total)
                self.finished.emit(result)
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.error.emit(T("msg_verify_raw_failed", reason=str(exc)))


class MergeFilesWorker(QThread):
    """多文件合并加载 — 对齐拼接成一个 echogram

    流程：逐个 .raw → open_single_file → compute_sv
          → 重采样到公共深度网格 → 按真实时间戳排序 → 去重 → 拼接
    逐文件处理并收集失败信息，完成后一次性返回合并结果。
    """
    finished = Signal(object)  # MergeResult（对齐合并后）
    error = Signal(str)
    progress = Signal(str)  # 文本状态
    progress_num = Signal(int, int)  # (当前文件数, 总数) 驱动进度条
    file_ready = Signal(object, int, int)  # (ds_Sv, 当前索引, 总数) 增量显示

    def __init__(self, raw_files: list[Path], config: dict):
        super().__init__()
        self.raw_files = raw_files
        self.config = deepcopy(config)
        self.echodata = None

    def run(self):
        try:
            from src.core.acoustic import compute_sv, open_single_file
            from src.core.merge import merge_aligned
        except Exception:
            self.error.emit(traceback.format_exc())
            return

        ds_list = []
        loaded_files = []
        loaded_paths = []
        failed_files = []
        single_echodata = None
        total = len(self.raw_files)

        for i, path in enumerate(self.raw_files):
            if self.isInterruptionRequested():
                return
            self.progress.emit(T("msg_loading_file", cur=i + 1, total=total, name=path.name))
            self.progress_num.emit(i, total)
            stage = "open_raw"
            try:
                echodata = open_single_file(path, self.config)
                stage = "compute_sv"
                ds = compute_sv(echodata, self.config)
                ds = ds.assign_coords(source_file=("ping_time", [str(path.resolve())] * ds.sizes["ping_time"]))
            except Exception as exc:
                failed_files.append(
                    FileFailure(
                        path=path.name,
                        stage=stage,
                        error=str(exc),
                        traceback=traceback.format_exc(),
                    )
                )
                self.progress.emit(T("msg_raw_failed", cur=i + 1, total=total, name=path.name))
                self.progress_num.emit(i + 1, total)
                continue

            ds_list.append(ds)
            loaded_files.append(path.name)
            loaded_paths.append(path)
            single_echodata = echodata
            self.progress_num.emit(i + 1, total)
            # 只发送轻量进度，不把完整 Dataset 交给主线程做增量 vstack。
            self.progress.emit(T("msg_raw_loaded", cur=i + 1, total=total, name=path.name))

        if self.isInterruptionRequested():
            return

        if not ds_list:
            details = "\n".join(
                f"{item.path} [{item.stage}]: {item.error}\n{item.traceback}"
                for item in failed_files
            )
            self.error.emit(f"{details}\n{T('msg_raw_all_failed')}")
            return

        try:
            if len(ds_list) == 1:
                merged = ds_list[0]
            else:
                self.progress.emit(T("msg_merging_files", n=len(ds_list)))
                merged = merge_aligned(ds_list, dedup=True)
        except Exception:
            self.error.emit(traceback.format_exc())
            return

        self.echodata = single_echodata if len(ds_list) == 1 else None
        self.finished.emit(
            MergeResult(
                dataset=merged,
                loaded_files=tuple(loaded_files),
                loaded_paths=tuple(loaded_paths),
                failed_files=tuple(failed_files),
            )
        )


class NoiseRemovalWorker(QThread):
    """噪声去除"""
    finished = Signal(object)  # xr.Dataset
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, ds_Sv, config: dict, manual_mask=None, analysis_ds=None, automatic=True):
        super().__init__()
        self.ds_Sv = ds_Sv
        self.config = deepcopy(config)
        self.manual_mask = manual_mask
        self.analysis_ds = analysis_ds
        self.automatic = bool(automatic)

    def run(self):
        try:
            self.progress.emit(T("msg_removing_noise"))
            if self.automatic:
                ds = remove_noise(self.ds_Sv, self.config, self.manual_mask, self.analysis_ds)
            else:
                ds = apply_manual_mask(self.ds_Sv, self.manual_mask)
            self.finished.emit(ds)
        except Exception:
            self.error.emit(traceback.format_exc())


class DetectSeafloorWorker(QThread):
    """底部检测 — 支持 basic/enhanced/afsc 三种方法"""
    finished = Signal(object)  # np.ndarray (n_pings,) — sample indices
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, ds_Sv, config: dict):
        super().__init__()
        self.ds_Sv = ds_Sv
        self.config = deepcopy(config)

    def run(self):
        try:
            from src.core.bottom_detection import detect_bottom
            from src.core.region import (
                bottom_depth_to_sample_indices,
                get_echo_range_1d,
            )

            bottom_cfg = self.config.get("processing", {}).get("bottom_detection", {})
            method = bottom_cfg.get("method", "basic")
            offset_m = bottom_cfg.get("offset_m", 0.5)

            self.progress.emit(T("msg_bottom_detection", method=method))

            # 调用统一底部检测接口
            bottom_depth_m = detect_bottom(
                self.ds_Sv,
                method=method,
                offset_m=offset_m,
                # basic 参数
                threshold=bottom_cfg.get("threshold", -50.0),
                bin_skip_from_surface=bottom_cfg.get("bin_skip_from_surface", 200),
                # enhanced 参数
                peak_threshold=bottom_cfg.get("peak_threshold", -40.0),
                discrimination_threshold=bottom_cfg.get("discrimination_threshold", -50.0),
                saturation_threshold=bottom_cfg.get("saturation_threshold", -60.0),
                validation_window=bottom_cfg.get("validation_window", 15),
                validation_threshold=bottom_cfg.get("validation_threshold", 3.0),
                smoothing_window=bottom_cfg.get("smoothing_window", 11),
                # afsc 参数
                search_min=bottom_cfg.get("search_min", 10.0),
                window_len=bottom_cfg.get("window_len", 11),
                backstep=bottom_cfg.get("backstep", 35.0),
                source=bottom_cfg.get("source", "Sv_corrected"),
                search_max=bottom_cfg.get("search_max"),
                max_slope_m_per_ping=bottom_cfg.get("max_slope_m_per_ping", 2.0),
                min_echo_length_m=bottom_cfg.get("min_echo_length_m", 0.0),
                second_echo_suppression=bottom_cfg.get("second_echo_suppression", True),
                max_dropout_pings=bottom_cfg.get("max_dropout_pings", 10),
            )

            # 转换：深度(m) → sample index（优先逐 ping 2D depth/echo_range）
            if hasattr(self.ds_Sv, "__contains__") and (
                "depth" in self.ds_Sv or "echo_range" in self.ds_Sv
            ):
                from src.core.utils import get_vertical_coords_2d

                coords = get_vertical_coords_2d(
                    self.ds_Sv,
                    n_pings=len(np.asarray(bottom_depth_m).reshape(-1)),
                    require_physical=True,
                )
            else:
                coords = get_echo_range_1d(self.ds_Sv)
                if coords is None:
                    coords = np.arange(self.ds_Sv.sizes["range_sample"], dtype=float)

            bottom_indices = np.asarray(
                bottom_depth_to_sample_indices(bottom_depth_m, coords),
                dtype=np.float32,
            )
            self.finished.emit(
                BottomDetectionResult(
                    indices=bottom_indices,
                    valid_count=int(np.isfinite(bottom_indices).sum()),
                    total_count=int(bottom_indices.size),
                    method=method,
                )
            )
        except Exception:
            self.error.emit(traceback.format_exc())


class DetectSchoolsWorker(QThread):
    """鱼群检测"""
    finished = Signal(object)  # DataFrame
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, ds_Sv, config: dict):
        super().__init__()
        self.ds_Sv = ds_Sv
        self.config = deepcopy(config)

    def run(self):
        try:
            from src.core.school import detect_schools
            self.progress.emit(T("msg_detecting_schools"))
            df = detect_schools(self.ds_Sv, self.config)
            self.finished.emit(df)
        except Exception:
            self.error.emit(traceback.format_exc())


class QualityCheckWorker(QThread):
    """数据质量检查工作线程

    信号：
    - finished(dict): 质量检查结果
    - error(str): 错误信息
    - progress(str): 进度信息
    """
    finished = Signal(dict)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, ds_Sv, bottom=None):
        super().__init__()
        self.ds_Sv = ds_Sv
        self.bottom = bottom

    def run(self):
        try:
            from src.core.quality import check_bottom_line, check_sv_quality

            self.progress.emit(T("msg_quality_checking"))
            sv_result = check_sv_quality(self.ds_Sv)

            bl_result = None
            if self.bottom is not None:
                self.progress.emit(T("msg_quality_checking"))
                n_samples = self.ds_Sv.sizes.get("range_sample", 0)
                bl_result = check_bottom_line(self.bottom, n_samples)

            self.finished.emit({"sv": sv_result, "bottom": bl_result})

        except Exception:
            self.error.emit(traceback.format_exc())


class MultifreqAnalysisWorker(QThread):
    """多频率分析工作线程

    信号：
    - finished(object): 分析结果 (channel_summary, freq_comparison)
    - error(str): 错误信息
    - progress(str): 进度信息
    """
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, ds_Sv, config, channels=None):
        super().__init__()
        self.ds_Sv = ds_Sv
        self.config = deepcopy(config)
        self.channels = channels

    def run(self):
        try:
            from src.core.multifreq import (
                compare_frequencies,
                get_channel_summary,
                list_channels,
            )

            self.progress.emit(T("msg_multifreq_analyzing"))
            channel_summary = get_channel_summary(self.ds_Sv)

            channels = list_channels(self.ds_Sv)
            freq_comparison = None
            if len(channels) >= 2:
                self.progress.emit(T("msg_multifreq_analyzing"))
                freq_comparison = compare_frequencies(self.ds_Sv, self.config, self.channels)
            else:
                self.progress.emit("--")

            self.finished.emit({
                "channel_summary": channel_summary,
                "freq_comparison": freq_comparison,
                "channels": channels,
            })

        except Exception:
            self.error.emit(traceback.format_exc())


class RealSedWorker(QThread):
    """真实单体目标检测（分裂波束 SED）工作线程

    流程：compute_TS → detect_single_targets_real（阈值+脉冲长度+测角+补偿）
          → aggregate_targets_to_grid（按积分网格聚合 TS 统计）

    finished 信号发送 tuple(targets_df, grid_df)：
    - targets_df: 逐目标结果（用于 echogram 叠加）
    - grid_df: 网格聚合结果（用于 StatsDialog 表格展示）
    """
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)

    def __init__(
        self,
        echodata,
        ds_Sv,
        config,
        upper_depth_m=None,
        lower_depth_m=None,
        channel_id=None,
    ):
        super().__init__()
        self.echodata = echodata
        self.ds_Sv = ds_Sv
        self.config = deepcopy(config)
        self.upper_depth_m = upper_depth_m
        self.lower_depth_m = lower_depth_m
        self.channel_id = channel_id

    def run(self):
        try:
            from src.core.acoustic import _add_depth, _detect_waveform_mode
            from echopype.calibrate import compute_TS
            from src.core.sed import (
                aggregate_targets_to_grid,
                detect_single_targets_real,
                filter_targets_by_region,
            )

            self.progress.emit(T("msg_real_sed_running"))
            wm, em = (
                _detect_waveform_mode(self.echodata)
                if self.channel_id is None
                else _detect_waveform_mode(self.echodata, self.channel_id)
            )
            ds_TS = compute_TS(self.echodata, waveform_mode=wm, encode_mode=em)
            if "echo_range" in ds_TS:
                ds_TS = _add_depth(ds_TS, self.echodata)
            if self.channel_id is None:
                targets_df = detect_single_targets_real(self.echodata, ds_TS, self.config)
            else:
                targets_df = detect_single_targets_real(
                    self.echodata, ds_TS, self.config, channel_id=self.channel_id
                )
            targets_df = filter_targets_by_region(
                targets_df, self.upper_depth_m, self.lower_depth_m
            )

            # 按积分网格聚合（即使 targets_df 为空也输出全 NaN 网格）
            grid_df = aggregate_targets_to_grid(targets_df, self.ds_Sv, self.config)
            self.finished.emit((targets_df, grid_df))

        except Exception:
            self.error.emit(traceback.format_exc())


class MultiFileRealSedWorker(QThread):
    """逐个 raw 执行 SED，再按 ping_time 映射并统一聚合。"""

    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)

    def __init__(
        self,
        raw_files,
        ds_Sv,
        config,
        upper_depth_m=None,
        lower_depth_m=None,
        channel_id=None,
    ):
        super().__init__()
        self.raw_files = [Path(path) for path in raw_files]
        self.ds_Sv = ds_Sv
        self.config = deepcopy(config)
        self.upper_depth_m = upper_depth_m
        self.lower_depth_m = lower_depth_m
        self.channel_id = channel_id

    @staticmethod
    def _ping_time_ns(dataset) -> np.ndarray:
        if "ping_time" not in dataset:
            raise ValueError("SED dataset has no ping_time coordinate")
        return np.asarray(dataset["ping_time"].values).reshape(-1).astype("datetime64[ns]")

    @staticmethod
    def _map_targets(targets_df, local_times, global_lookup, source_file):
        mapped = targets_df.copy()
        if mapped.empty:
            mapped["source_file"] = pd.Series(dtype=str)
            mapped["local_ping_index"] = pd.Series(dtype=np.int64)
            return mapped
        if "ping_idx" not in mapped:
            raise ValueError("SED targets have no ping_idx column")

        local_values = pd.to_numeric(mapped["ping_idx"], errors="coerce").to_numpy()
        integer_local = np.isfinite(local_values) & (local_values == np.floor(local_values))
        local_indices = np.zeros(len(mapped), dtype=np.int64)
        local_indices[integer_local] = local_values[integer_local].astype(np.int64)
        valid_local = integer_local & (local_indices >= 0) & (local_indices < len(local_times))

        global_indices = np.full(len(mapped), -1, dtype=np.int64)
        local_time_ns = local_times.astype("datetime64[ns]").astype(np.int64)
        local_to_global = {}
        for row_index in np.flatnonzero(valid_local):
            local_index = local_indices[row_index]
            if local_index not in local_to_global:
                candidates = global_lookup.get(int(local_time_ns[local_index]), [])
                local_to_global[local_index] = candidates.pop(0) if candidates else -1
            global_indices[row_index] = local_to_global[local_index]
        keep = valid_local & (global_indices >= 0)
        mapped = mapped.loc[keep].copy()
        mapped["local_ping_index"] = local_indices[keep]
        mapped["ping_idx"] = global_indices[keep]
        mapped["source_file"] = source_file
        return mapped.reset_index(drop=True)

    def run(self):
        try:
            from echopype.calibrate import compute_TS
            from src.core.acoustic import _add_depth, _detect_waveform_mode, open_single_file
            from src.core.sed import (
                aggregate_targets_to_grid,
                detect_single_targets_real,
                filter_targets_by_region,
            )
        except Exception:
            self.error.emit(traceback.format_exc())
            return

        try:
            global_times = self._ping_time_ns(self.ds_Sv)
            global_lookup = {}
            for index, value in enumerate(global_times.astype(np.int64)):
                if not np.isnat(global_times[index]):
                    global_lookup.setdefault(int(value), []).append(index)
        except Exception:
            self.error.emit(traceback.format_exc())
            return

        frames = []
        failures = []
        successful_files = 0
        total = len(self.raw_files)
        for index, path in enumerate(self.raw_files):
            if self.isInterruptionRequested():
                self.progress.emit(T("msg_sed_cancelled"))
                return
            self.progress.emit(f"SED: {path.name} [{index + 1}/{total}]")
            stage = "open_raw"
            try:
                echodata = open_single_file(path, self.config)
                stage = "compute_ts"
                if self.channel_id is None:
                    waveform_mode, encode_mode = _detect_waveform_mode(echodata)
                else:
                    waveform_mode, encode_mode = _detect_waveform_mode(echodata, self.channel_id)
                ds_TS = compute_TS(
                    echodata,
                    waveform_mode=waveform_mode,
                    encode_mode=encode_mode,
                )
                if "echo_range" in ds_TS:
                    ds_TS = _add_depth(ds_TS, echodata)
                stage = "detect_targets"
                if self.channel_id is None:
                    targets_df = detect_single_targets_real(echodata, ds_TS, self.config)
                else:
                    targets_df = detect_single_targets_real(
                        echodata, ds_TS, self.config, channel_id=self.channel_id
                    )
                local_times = self._ping_time_ns(ds_TS)
                frames.append(
                    self._map_targets(
                        targets_df, local_times, global_lookup, path.name
                    )
                )
                successful_files += 1
            except Exception as exc:
                failures.append(
                    FileFailure(
                        path=path.name,
                        stage=stage,
                        error=str(exc),
                        traceback=traceback.format_exc(),
                    )
                )
                self.progress.emit(T("msg_sed_file_failed", path=path.name, stage=stage))

            if self.isInterruptionRequested():
                self.progress.emit(T("msg_sed_cancelled"))
                return

        if successful_files == 0:
            details = "\n".join(
                f"{failure.path} [{failure.stage}]: {failure.error}"
                for failure in failures
            )
            self.error.emit(T("msg_sed_all_failed", details=details))
            return

        try:
            if frames:
                targets_df = pd.concat(frames, ignore_index=True, sort=False)
            else:
                targets_df = pd.DataFrame()
            for column in ("target_id", "ping_idx", "range_m", "ts_db"):
                if column not in targets_df:
                    targets_df[column] = pd.Series(dtype=float)
            targets_df = filter_targets_by_region(
                targets_df, self.upper_depth_m, self.lower_depth_m
            )
            targets_df = targets_df.sort_values(
                ["ping_idx", "local_ping_index"], kind="stable"
            ).reset_index(drop=True)
            targets_df["target_id"] = np.arange(1, len(targets_df) + 1)
            grid_df = aggregate_targets_to_grid(targets_df, self.ds_Sv, self.config)
        except Exception:
            self.error.emit(traceback.format_exc())
            return

        self.finished.emit(
            MultiFileSedResult(
                targets_df=targets_df,
                grid_df=grid_df,
                failed_files=tuple(failures),
            )
        )


class SvStatsWorker(QThread):
    """Sv 统计摘要工作线程"""
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, ds_Sv):
        super().__init__()
        self.ds_Sv = ds_Sv

    def run(self):
        try:
            from src.core.density import sv_statistics_summary
            self.progress.emit(T("msg_sv_stats"))
            result = sv_statistics_summary(self.ds_Sv)
            self.finished.emit(result)
        except Exception:
            self.error.emit(traceback.format_exc())


class TransectSplitWorker(QThread):
    """Transect 分段工作线程"""
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, ds_Sv, method="time_gap", max_gap_s=60.0):
        super().__init__()
        self.ds_Sv = ds_Sv
        self.method = method
        self.max_gap_s = max_gap_s

    def run(self):
        try:
            from src.core.multifreq import get_channel_summary, split_transects
            self.progress.emit(T("msg_transect_split"))
            transect_ids = split_transects(self.ds_Sv, method=self.method, max_gap_s=self.max_gap_s)
            n_transects = int(transect_ids.max()) + 1 if len(transect_ids) > 0 else 0
            summary = get_channel_summary(self.ds_Sv)
            self.finished.emit({
                "transect_ids": transect_ids,
                "n_transects": n_transects,
                "channel_summary": summary,
            })
        except Exception:
            self.error.emit(traceback.format_exc())

class IntegrationWorker(QThread):
    """回声积分工作线程

    信号：
    - finished(object): IntegrationResult 积分结果
    - error(str): 错误信息
    - progress(str): 进度信息
    - progress_percent(int): 进度百分比 (0-100)
    """
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)
    progress_percent = Signal(int)

    def __init__(
        self, ds_Sv, config, surface_depth_m=None, max_depth_m=None,
        noise_enabled=None, manual_mask=None, line_manager=None,
        analysis_region=None, region_enabled=False, channel_id="", raw_paths=(),
    ):
        super().__init__()
        self.ds_Sv = ds_Sv
        self.config = deepcopy(config)
        if surface_depth_m is None:
            surface_depth_m = config.get("surface_line", {}).get("depth_m", 0.0)
            if line_manager is not None:
                surface = line_manager.get(line_manager.SURFACE_ID)
                if surface.kind == "derived" and surface.reference_id == line_manager.ZERO_ID:
                    surface_depth_m = surface.offset_m
        self.surface_depth_m = float(surface_depth_m)
        self.max_depth_m = max_depth_m
        self.noise_enabled = noise_enabled
        self.manual_mask = None if manual_mask is None else manual_mask.copy()
        self.line_manager = deepcopy(line_manager)
        self.analysis_region = deepcopy(analysis_region)
        self.region_enabled = bool(region_enabled)
        self.channel_id = str(channel_id)
        self.raw_paths = tuple(raw_paths)
        self.processed_dataset = None
        self.analysis_dataset = ds_Sv
        self.run_metadata = None

    def run(self):
        try:
            from src.core.integration import (
                ESUType,
                create_integration_grid,
                grid_bottom_depth,
                integrate,
            )

            cfg = self.config.get("integration", {})
            esu_type = ESUType(cfg.get("esu_type", "pings"))
            esu_size = float(cfg.get("esu_size", 500.0))
            layer_width = float(cfg.get("layer_width", 5.0))
            min_threshold = float(cfg.get("min_threshold", -70.0))
            max_threshold = float(cfg.get("max_threshold", 0.0))
            ts_default = float(cfg.get("ts_default", -30.0))

            self.progress.emit(T("msg_integration_running"))
            integration_ds = self.ds_Sv
            if self.noise_enabled is not None:
                from src.core.processing import prepare_analysis_dataset

                self.processed_dataset, integration_ds = prepare_analysis_dataset(
                    self.ds_Sv, self.config, self.noise_enabled, self.manual_mask,
                    self.line_manager, self.analysis_region, self.region_enabled,
                )
            self.analysis_dataset = integration_ds
            max_depth_m = self.max_depth_m
            if max_depth_m is None:
                max_depth_m = grid_bottom_depth(integration_ds)
            grid = create_integration_grid(
                integration_ds,
                esu_type=esu_type,
                esu_size=esu_size,
                layer_width=layer_width,
                surface_depth_m=self.surface_depth_m,
                max_depth_m=max_depth_m,
            )

            def _progress_cb(current: int, total: int):
                if total > 0:
                    self.progress_percent.emit(int(current / total * 100))

            result = integrate(
                integration_ds,
                grid,
                min_threshold=min_threshold,
                max_threshold=max_threshold,
                exclude_below_bottom=False,
                ts_default_db=ts_default,
                progress_callback=_progress_cb,
            )
            from src.core.provenance import execution_metadata

            self.run_metadata = execution_metadata(
                self.config,
                channel_id=self.channel_id,
                raw_paths=self.raw_paths,
                noise_enabled=self.noise_enabled,
                manual_mask=self.manual_mask,
                line_manager=self.line_manager,
                analysis_region=self.analysis_region,
                region_enabled=self.region_enabled,
                surface_depth_m=self.surface_depth_m,
                max_depth_m=max_depth_m,
                integration_settings={
                    "esu_type": esu_type.value,
                    "esu_size": esu_size,
                    "layer_width_m": layer_width,
                    "min_threshold_db": min_threshold,
                    "max_threshold_db": max_threshold,
                    "ts_default_db": ts_default,
                    "exclude_below_bottom": False,
                },
            )
            self.finished.emit(result)

        except Exception:
            self.error.emit(traceback.format_exc())
