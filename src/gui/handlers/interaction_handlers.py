"""Mixin: 交互操作：鼠标/区域交互、撤销重做、视图控制、导出"""

import logging
from copy import deepcopy
from pathlib import Path

import numpy as np

from src.gui.i18n import T
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox

from src.core.processing import apply_manual_mask
from src.core.utils import linear_mean_sv_db, squeeze_sv, vertical_profile
from src.gui.export_dialog import ExportDialog
from src.gui.toolbars import MouseMode
from src.viz.cursor_coordinates import CursorCoordinates, TargetGrid, depth_at

logger = logging.getLogger(__name__)


class InteractionMixin:
    """交互操作：鼠标/区域交互、撤销重做、视图控制、导出"""

    def _on_mode_changed(self, mode: MouseMode):
        self._current_mode = mode
        self.statusbar.set_status(T("msg_mode", mode=mode.name))

    def _set_split_vertical(self, vertical):
        self.echogram_splitter.setOrientation(Qt.Vertical if vertical else Qt.Horizontal)
        self.echogram_splitter.setSizes([550, 450] if vertical else [500, 500])

    def _set_sed_visible(self, visible):
        self.echogram.set_linked_crosshair()
        self.sed_echogram.set_linked_crosshair()
        self.sed_echogram._update_hover(None)
        # 隐藏期间 TS 的像素尺寸和视口可能过时，首次布局不能反向覆盖 Sv。
        self._syncing_dual_view = True
        try:
            self.sed_plot_card.setVisible(visible)
            self._set_canvas_has_data(not self.plot_card.isHidden())
            if visible:
                self._set_split_vertical(self._act_vertical.isChecked())
                self._sync_sed_lines()
                self._align_legends()
                self.sed_echogram.set_view_state(*self.echogram.get_view_state())
            else:
                self.echogram._layout_legend()
                self.echogram._resize_view()
        finally:
            self._syncing_dual_view = False

    def _set_sed_targets(self, targets):
        self.sed_echogram.set_single_targets(targets)
        if targets is not None and not targets.empty:
            self._act_sed.setChecked(True)

    def _sync_sed_lines(self):
        sv = self.echogram
        lines = sv.get_lines()
        if not sv._overlay_visibility["bottom"]:
            lines.pop("bottom", None)
        self.sed_echogram.set_lines(lines, sv._named_line_colors)

    def _align_legends(self):
        # 小数刻度或中英文标签宽度不同，上下分屏时仍要让 ping 列逐像素对齐。
        sv, ts = self.echogram, self.sed_echogram
        if self.echogram_splitter.orientation() != Qt.Vertical or sv.legend.width() == ts.legend.width():
            return
        width = max(r.legend.preferred_width(r.height()) for r in (sv, ts))
        for r in (sv, ts):
            if r.legend.width() != width:
                r._layout_legend(width)
                r._resize_view()

    def _sync_dual_view(self, source, peer):
        if self._syncing_dual_view or self.sed_plot_card.isHidden():
            return
        self._syncing_dual_view = True
        try:
            self._align_legends()
            peer.set_view_state(*source.get_view_state())
        finally:
            self._syncing_dual_view = False

    def _link_cursor(self, peer, ping, sample):
        if not self.sed_plot_card.isHidden() and not self._syncing_dual_view:
            peer.set_linked_crosshair(ping, sample)

    def _on_canvas_data_changed(self):
        self._show_workspace_view()
        self.nav_bar.set_thumbnail(self.echogram.get_data())
        self.sed_echogram.set_data_shape(*self.echogram.get_data().shape)
        ds = self._ds_Sv
        self.echogram.target_grid = self.sed_echogram.target_grid = TargetGrid(ds)
        self._cursor_coords = CursorCoordinates(ds)
        coord = self._cursor_coords.depth
        if coord is not None:
            profile = vertical_profile(coord, np.arange(coord.shape[-1]))
            self.plot_card.depth_ruler.set_profile(profile)
        self.sed_echogram.set_depth_coordinates(coord)
        self.sed_plot_card.depth_ruler.set_profile(self.plot_card.depth_ruler._profile)
        if ds is None:
            return
        combo = self.property_panel.processing.combo_channel
        idx = combo.findData(self._current_channel)
        self.plot_card.set_title_channel(combo.itemText(idx) if idx >= 0 else self._current_channel)

    def _on_sv_variable_switched(self, key):
        ds = self._ds_Sv
        if ds is None or key not in ("Sv", "Sv_corrected") or key not in ds:
            return
        # 只切换显示，分析仍优先使用当前通道的 Sv_corrected。
        self.plot_card.set_sv_variable(key == "Sv_corrected")
        self.echogram.set_data(squeeze_sv(ds[key].values), preserve_view=True)
        self._set_canvas_has_data(True)

    def _update_depth_at_cursor(self, ping: float, sample: float):
        cache = getattr(self, "_cursor_coords", None)
        if cache is None or cache.dataset is not self._ds_Sv:
            cache = self._cursor_coords = CursorCoordinates(self._ds_Sv)
        pidx = round(ping)
        depth, timestamp = np.nan, None
        if 0 <= pidx < cache.size:
            depth = depth_at(cache.depth, pidx, round(sample))
            if cache.times is not None:
                timestamp = cache.times[pidx]
                if isinstance(timestamp, np.datetime64) and np.isnat(timestamp):
                    timestamp = None
        self.statusbar.set_ping_time(timestamp)
        self.statusbar.set_depth_info(depth)
        return depth

    def _on_probe_moved(self, ping, sample):
        depth = self._update_depth_at_cursor(ping, sample)
        pidx = round(ping)
        lat, lon = self._cursor_coords.gps(pidx)
        self.statusbar.set_gps_info(lat, lon)
        gps = self.statusbar.lbl_gps.text() if lat is not None else "--"
        self.plot_card.probe.update_probe(pidx, depth, gps_text=gps)

    def _on_region_selected(self, x1, y1, x2, y2):
        if self._current_mode == MouseMode.SELECT_NOISE:
            self._add_noise_region(x1, y1, x2, y2)
        elif self._current_mode == MouseMode.INSPECT:
            self._inspect_region(x1, y1, x2, y2)

    def _add_noise_region(self, x1, y1, x2, y2):
        if self._ds_Sv is None:
            return
        sv = squeeze_sv(self._ds_Sv["Sv"].values)
        px1, px2 = max(0, int(min(x1, x2))), min(sv.shape[0], int(max(x1, x2)))
        py1, py2 = max(0, int(min(y1, y2))), min(sv.shape[1], int(max(y1, y2)))
        if px2 <= px1 or py2 <= py1:
            return

        self._record_noise_edit()
        if self._noise_mask_manual is None:
            self._noise_mask_manual = np.zeros(sv.shape, dtype=bool)
        self._noise_mask_manual[px1:px2, py1:py2] = True
        region = {
            "px1": px1, "py1": py1, "px2": px2, "py2": py2,
            "mean_sv": linear_mean_sv_db(sv[px1:px2, py1:py2]),
        }
        rid = self._add_noise_row(region)
        self._noise_regions[rid] = {"id": rid, **region}

        # 新框只增加屏蔽像素，保留已有校正值，避免重复计算背景噪声。
        ds = self._ds_Sv
        if self._noise_enabled is True and not self._noise_applied:
            self._stale_results.add("noise")
        elif self._noise_enabled is False:
            self._stale_results.discard("noise")
        if "Sv_corrected" in ds:
            corrected = ds["Sv_corrected"]
            values = corrected.values.copy()
            values[..., px1:px2, py1:py2] = np.nan
            ds = ds.assign(Sv_corrected=corrected.copy(data=values, deep=False))
        else:
            ds = apply_manual_mask(ds, self._noise_mask_manual)
        self.echogram.set_noise_mask(self._noise_mask_manual)
        self._display_noise_result(ds)
        self._mark_results_stale("bottom", "schools", "integration", "real_sed")
        self._save_file_state()

    def _add_noise_row(self, region):
        px1, px2 = region["px1"], region["px2"]
        py1, py2 = region["py1"], region["py2"]
        return self.region_table.add_region(
            name=T("region_noise"), region_type=T("region_noise"),
            ping_range=f"{px1}-{px2}", depth_range=f"{py1}-{py2}",
            area=(px2 - px1) * (py2 - py1), mean_sv=region["mean_sv"],
            region_id=region.get("id"),
        )

    def _sync_noise_rows(self):
        self.region_table.remove_regions_by_type(T("region_noise"))
        for region in self._noise_regions.values():
            self._add_noise_row(region)

    def _inspect_region(self, x1, y1, x2, y2):
        if self._ds_Sv is None:
            return
        sv = self.echogram.get_data()
        if sv is None:
            return

        px1, px2 = int(min(x1, x2)), int(max(x1, x2))
        py1, py2 = int(min(y1, y2)), int(max(y1, y2))
        px1, py1 = max(0, px1), max(0, py1)
        px2 = min(sv.shape[0], px2)
        py2 = min(sv.shape[1], py2)

        if px2 <= px1 or py2 <= py1:
            return

        region_data = sv[px1:px2, py1:py2]
        valid = region_data[np.isfinite(region_data)]
        if len(valid) == 0:
            return

        # Sv 为对数值，必须在线性域平均后转换回 dB。
        mean_sv = float(10 * np.log10(np.mean(10.0 ** (valid / 10.0))))
        self.region_table.add_region(
            name=T("region_inspect"), region_type=T("region_inspect"),
            ping_range=f"{px1}-{px2}", depth_range=f"{py1}-{py2}",
            area=(px2 - px1) * (py2 - py1), mean_sv=mean_sv,
        )
        self.statusbar.set_status(T("msg_region_sv_avg", val=mean_sv))

    def _on_region_deleted(self, region_id: int):
        self.region_table.remove_region(region_id)
        if region_id not in self._noise_regions:
            return
        self._record_noise_edit()
        del self._noise_regions[region_id]
        # 基础掩膜与剩余框取并集，重叠部分只在最后一个框删除时恢复。
        mask = deepcopy(self._noise_base_mask)
        if self._noise_regions and mask is None:
            mask = np.zeros_like(self._noise_mask_manual, dtype=bool)
        for box in self._noise_regions.values():
            mask[box["px1"]:box["px2"], box["py1"]:box["py2"]] = True
        self._restore_noise_mask(mask)

    # ═══════════════════════════════════════════════════════
    # 撤销/重做
    # ═══════════════════════════════════════════════════════

    def _push_noise_snapshot(self, stack, meta):
        # .ep 1.3 的历史项只含掩膜，框信息仅在本次会话的平行栈中保存。
        stack.append(("noise_mask", deepcopy(self._noise_mask_manual)))
        meta.append(deepcopy((self._noise_base_mask, self._noise_regions)))

    def _record_noise_edit(self):
        self._push_noise_snapshot(self._undo_stack, self._noise_undo_meta)
        self._redo_stack.clear()
        self._noise_redo_meta.clear()
        self.echogram._line_redo_stacks.clear()

    def _restore_noise_mask(self, mask):
        self._noise_mask_manual = mask
        self.echogram.set_noise_mask(mask)
        self._save_file_state()
        self._mark_results_stale("noise", "bottom", "schools", "integration", "real_sed")
        self._apply_noise_params(automatic=self._noise_enabled is True)

    def _on_line_undo_recorded(self, line_id: str, snapshot) -> None:
        """同步渲染器记录的线段撤销快照到当前通道历史。"""
        action = f"line:{line_id}"
        self._undo_stack.append((action, np.asarray(snapshot, dtype=np.float32).copy()))
        echogram = getattr(self, "echogram", None)
        max_steps = getattr(echogram, "_max_undo_steps", 50)
        matching = [i for i, (act, _data) in enumerate(self._undo_stack) if act == action]
        while len(matching) > max_steps:
            self._undo_stack.pop(matching.pop(0))
        self._redo_stack.clear()
        self._noise_redo_meta.clear()
        if echogram is not None and hasattr(echogram, "_line_redo_stacks"):
            echogram._line_redo_stacks.clear()

    def _on_renderer_line_undone(self, line_id: str, redo_snapshot) -> None:
        """渲染器快捷键或右键撤销后，同步主窗口撤销/重做栈。"""
        action = f"line:{line_id}"
        for idx in range(len(self._undo_stack) - 1, -1, -1):
            if self._undo_stack[idx][0] == action:
                self._undo_stack.pop(idx)
                break
        self._redo_stack.append((action, np.asarray(redo_snapshot, dtype=np.float32).copy()))
        self.statusbar.set_status(T("undo"))

    def _on_renderer_line_redone(self, line_id: str, undo_snapshot) -> None:
        """渲染器快捷键或右键重做后，同步主窗口撤销/重做栈。"""
        action = f"line:{line_id}"
        for idx in range(len(self._redo_stack) - 1, -1, -1):
            if self._redo_stack[idx][0] == action:
                self._redo_stack.pop(idx)
                break
        self._undo_stack.append((action, np.asarray(undo_snapshot, dtype=np.float32).copy()))
        self.statusbar.set_status(T("redo"))

    def _undo(self):
        InteractionMixin._restore_edit(self, redo=False)

    def _redo(self):
        InteractionMixin._restore_edit(self, redo=True)

    def _restore_edit(self, *, redo):
        stack = self._redo_stack if redo else self._undo_stack
        other = self._undo_stack if redo else self._redo_stack
        restore = getattr(getattr(self, "echogram", None), "_redo_line" if redo else "_undo_line", None)
        if not stack and restore:
            restore()
            return
        while stack:
            action, data = stack[-1]
            if action == "noise_mask":
                stack.pop()
                meta = self._noise_redo_meta if redo else self._noise_undo_meta
                other_meta = self._noise_undo_meta if redo else self._noise_redo_meta
                self._push_noise_snapshot(other, other_meta)
                if meta:
                    self._noise_base_mask, self._noise_regions = meta.pop()
                else:
                    self._noise_base_mask = data.copy() if data is not None else None
                    self._noise_regions = {}
                self._sync_noise_rows()
                self._restore_noise_mask(data)
                self.statusbar.set_status(T("redo" if redo else "undo"))
                return
            if isinstance(action, str) and action.startswith("line:") and restore:
                # 与右键、快捷键共用渲染器信号，由回调移动历史记录，避免重复入栈。
                if restore(line_id=action.split(":", 1)[1]):
                    return
            stack.pop()

    # ═══════════════════════════════════════════════════════
    # 视图
    # ═══════════════════════════════════════════════════════

    def _reset_view(self):
        self.echogram.reset_view()

    def _clear_noise_regions(self):
        if (self._noise_mask_manual is None and not self._noise_regions
                and self._noise_base_mask is None):
            return
        self._record_noise_edit()
        self._noise_regions.clear()
        self._noise_base_mask = None
        self._sync_noise_rows()
        self._restore_noise_mask(None)
        self.statusbar.set_status(T("msg_noise_cleared"))

    def _clear_schools(self):
        if self._schools_mask is None and self._schools_df is None:
            return
        self._schools_mask = None
        self._schools_df = None
        self.stats_dialog.update_schools(None)
        self.property_panel.stats.update_schools(None)
        self.echogram.set_school_mask(None)
        self._save_file_state()
        self.statusbar.set_status(T("msg_schools_cleared"))
        self._refresh_workbench()

    # ═══════════════════════════════════════════════════════
    # 导出
    # ═══════════════════════════════════════════════════════

    def _export_bottom_csv(self):
        from src.core.export import export_bottom_csv

        if self._ds_Sv is None or not any(line.id == "bottom" for line in self.line_manager):
            self.statusbar.set_status(T("line_no_bottom"))
            return
        path, _ = QFileDialog.getSaveFileName(self, T("line_export"), "bottom.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            times = self._ds_Sv["ping_time"].values
            depths = self.line_manager.resolve_for_pings("bottom", times)
            export_bottom_csv(self._ds_Sv, depths, path)
        except Exception as exc:
            self.statusbar.set_status(T("stats_export_failed"))
            QMessageBox.critical(self, T("stats_export_failed"), T("msg_export_failed", errors=exc))
            return
        self.statusbar.set_status(T("line_exported", path=path))

    def _export(self):
        dlg = ExportDialog(self)
        if dlg.exec() != ExportDialog.Accepted:
            return

        from src.core.export import (
            export_schools_to_csv,
        )
        formats = dlg.get_formats()
        content = dlg.get_content()
        if not formats:
            QMessageBox.warning(self, T("dialog_warning"), T("msg_load_data_first"))
            return

        required_results = []
        if content.get("schools"):
            required_results.append("schools")
        if content.get("grid"):
            required_results.append("integration")
        if content.get("real_sed"):
            required_results.append("real_sed")
        if content.get("sv") and self._ds_Sv is not None and "Sv_corrected" in self._ds_Sv:
            required_results.append("noise")
        if required_results and not self._ensure_result_exportable(*required_results):
            return

        # 只解析路径，不提前创建目录；取消冲突确认时不产生文件系统写入。
        output_dir = Path(self._config["output"]["dir"])
        sv_stem = "sv_data_partial" if self._input_incomplete else "sv_data"

        # 先完整枚举本批目标，再开始任何写入，保证取消时整批不落盘。
        targets = []
        if content.get("sv") and self._ds_Sv is not None:
            if "zarr" in formats:
                targets.append(output_dir / f"{sv_stem}.zarr")
            if "netcdf" in formats:
                targets.append(output_dir / f"{sv_stem}.nc")
            if "csv" in formats:
                targets.append(output_dir / f"{sv_stem}.csv")
        if content.get("schools") and self._schools_df is not None and not self._schools_df.empty:
            if "csv" in formats:
                targets.append(output_dir / "schools.csv")
        grid_df = getattr(self, "_integration_df", None)
        if content.get("grid") and grid_df is not None and not grid_df.empty:
            if "csv" in formats:
                targets.append(output_dir / "grid_stats.csv")
        sed_targets_df = getattr(self, "_real_sed_df", None)
        sed_grid_df = getattr(self, "_real_sed_grid_df", None)
        if content.get("real_sed") and "csv" in formats:
            if sed_targets_df is not None and not sed_targets_df.empty:
                targets.append(output_dir / "sed_targets.csv")
            if sed_grid_df is not None and not sed_grid_df.empty:
                targets.append(output_dir / "sed_grid.csv")
        if "excel" in formats:
            targets.append(output_dir / "results.xlsx")

        existing_zarr = [path for path in targets if path.suffix.lower() == ".zarr" and path.exists()]
        if existing_zarr:
            QMessageBox.warning(
                self,
                T("dialog_warning"),
                T("msg_export_zarr_exists", paths="\n".join(str(path) for path in existing_zarr)),
            )
            return
        conflicts = [path for path in targets if path.exists()]
        if conflicts:
            choice = QMessageBox.question(
                self,
                T("export_overwrite_title"),
                T("export_overwrite_prompt", paths="\n".join(str(path) for path in conflicts)),
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                QMessageBox.No,
            )
            if choice != QMessageBox.Yes:
                self.statusbar.set_status(T("msg_export_cancelled"))
                return

        exported = []
        failures = []

        def _run_export(target: Path, fn) -> bool:
            try:
                exported.append(fn())
                return True
            except FileExistsError:
                raise
            except Exception as exc:
                logger.exception("导出失败: %s", target)
                failures.append((target, str(exc)))
                return False

        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            logger.exception("创建导出目录失败: %s", output_dir)
            msg = T("msg_export_failed", errors=f"{output_dir}: {exc}")
            QMessageBox.critical(self, T("dialog_error"), msg)
            if hasattr(self, "_append_error_message"):
                self._append_error_message(msg)
            self.statusbar.set_status(msg.splitlines()[0])
            return

        # 按内容导出
        if content.get("sv") and self._ds_Sv is not None:
            from src.core.export import (
                export_sv_to_csv,
                export_to_netcdf,
                export_to_zarr,
            )
            if "zarr" in formats:
                target = output_dir / f"{sv_stem}.zarr"
                try:
                    _run_export(target, lambda t=target: export_to_zarr(self._get_analysis_ds(), t))
                except FileExistsError as exc:
                    QMessageBox.warning(self, T("dialog_warning"), str(exc))
                    return
            if "netcdf" in formats:
                target = output_dir / f"{sv_stem}.nc"
                _run_export(target, lambda t=target: export_to_netcdf(self._get_analysis_ds(), t))
            if "csv" in formats:
                target = output_dir / f"{sv_stem}.csv"
                _run_export(target, lambda t=target: export_sv_to_csv(self._get_analysis_ds(), t))

        if content.get("schools") and self._schools_df is not None and not self._schools_df.empty:
            if "csv" in formats:
                target = output_dir / "schools.csv"
                _run_export(target, lambda t=target: export_schools_to_csv(self._schools_df, t))

        if content.get("grid") and grid_df is not None and not grid_df.empty:
            if "csv" in formats:
                from src.core.export import export_density_to_csv
                target = output_dir / "grid_stats.csv"
                _run_export(target, lambda t=target: export_density_to_csv(grid_df, t))

        if content.get("real_sed") and "csv" in formats:
            from src.core.export import export_real_sed_to_csv
            if sed_targets_df is not None and not sed_targets_df.empty:
                target = output_dir / "sed_targets.csv"
                _run_export(target, lambda t=target: export_real_sed_to_csv(sed_targets_df, t))
            if sed_grid_df is not None and not sed_grid_df.empty:
                target = output_dir / "sed_grid.csv"
                _run_export(target, lambda t=target: export_real_sed_to_csv(sed_grid_df, t))

        if "excel" in formats:
            schools = self._schools_df if content.get("schools") else None
            sed_targets = sed_targets_df if content.get("real_sed") else None
            sed_grid = sed_grid_df if content.get("real_sed") else None
            from src.core.export import export_to_excel
            target = output_dir / "results.xlsx"
            _run_export(
                target,
                lambda t=target: export_to_excel(
                    schools,
                    grid_df if content.get("grid") else None,
                    t,
                    sed_targets_df=sed_targets,
                    sed_grid_df=sed_grid,
                ),
            )

        if failures:
            error_lines = "\n".join(f"{path}: {err}" for path, err in failures)
            if exported:
                msg = T("msg_export_partial", ok=len(exported), fail=len(failures), errors=error_lines)
            else:
                msg = T("msg_export_failed", errors=error_lines)
            QMessageBox.critical(self, T("dialog_error"), msg)
            if hasattr(self, "_append_error_message"):
                self._append_error_message(msg)
            self.statusbar.set_status(msg.splitlines()[0])
            return

        self.statusbar.set_status(T("msg_export_done", n=len(exported), dir=output_dir))
