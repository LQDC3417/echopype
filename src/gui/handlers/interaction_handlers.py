"""Mixin: 交互操作：鼠标/区域交互、撤销重做、视图控制、导出"""

import logging
from pathlib import Path

import numpy as np

from src.gui.i18n import T
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QFileDialog, QMessageBox

from src.core.utils import squeeze_sv
from src.gui.export_dialog import ExportDialog
from src.gui.toolbars import MouseMode

logger = logging.getLogger(__name__)


class InteractionMixin:
    """交互操作：鼠标/区域交互、撤销重做、视图控制、导出"""

    def _on_mode_changed(self, mode: MouseMode):
        self._current_mode = mode
        self.statusbar.set_status(T("msg_mode", mode=mode.name))

    def _on_canvas_data_changed(self):
        self._show_workspace_view()
        self.nav_bar.set_thumbnail(self.echogram.get_data())
        ds = self._ds_Sv
        if ds is None:
            return
        if "depth" in ds or "echo_range" in ds:
            self.plot_card.set_depth_coordinates(ds)
        combo = self.property_panel.processing.combo_channel
        idx = combo.findData(self._current_channel)
        self.plot_card.set_title_channel(combo.itemText(idx) if idx >= 0 else self._current_channel)

    def _on_sv_variable_switched(self, key):
        if key in self._variable_cache:
            self.variable_list.setCurrentRow(1 if key == "Sv_corrected" else 0)

    def _update_depth_at_cursor(self, ping: float, sample: float):
        """按当前 ping 读取物理坐标，避免在每次移动时加载整个二维剖面。"""
        ds = self._ds_Sv
        pidx, idx = round(ping), round(sample)
        depth, timestamp = float("nan"), None
        if ds is not None and 0 <= pidx < ds.sizes["ping_time"]:
            timestamp = ds["ping_time"].values[pidx]
            coord = ds.get("depth", ds.get("echo_range"))
            if coord is not None:
                if "channel" in coord.dims:
                    coord = coord.isel(channel=0)
                if "ping_time" in coord.dims:
                    coord = coord.isel(ping_time=pidx)
                if 0 <= idx < coord.size:
                    depth = float(coord.values[idx])
        self.statusbar.set_ping_time(timestamp)
        self.statusbar.set_depth_info(depth)
        return depth

    def _on_probe_moved(self, ping, sample):
        depth = self._update_depth_at_cursor(ping, sample)
        ds = self._ds_Sv
        pidx = round(ping)
        lat = lon = None
        if ds is not None and "latitude" in ds and "longitude" in ds:
            coords = [ds[key] for key in ("latitude", "longitude")]
            if all(c.dims == ("ping_time",) and 0 <= pidx < c.size for c in coords):
                values = [float(c.values[pidx]) for c in coords]
                if np.isfinite(values).all():
                    lat, lon = values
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
        h, w = sv.shape
        previous_mask = (
            self._noise_mask_manual.copy()
            if self._noise_mask_manual is not None
            else None
        )

        if self._noise_mask_manual is None:
            self._noise_mask_manual = np.zeros((h, w), dtype=bool)

        px1 = max(0, int(min(x1, x2)))
        py1 = max(0, int(min(y1, y2)))
        px2 = min(h, int(max(x1, x2)))
        py2 = min(w, int(max(y1, y2)))

        if px2 <= px1 or py2 <= py1:
            self._noise_mask_manual = previous_mask
            return

        self._noise_mask_manual[px1:px2, py1:py2] = True
        self._undo_stack.append(("noise_mask", previous_mask))
        self._redo_stack.clear()

        self.echogram.set_noise_mask(self._noise_mask_manual)
        self.region_table.add_region(
            name=T("region_noise"), region_type=T("region_noise"),
            ping_range=f"{px1}-{px2}", depth_range=f"{py1}-{py2}",
            area=(px2 - px1) * (py2 - py1), mean_sv=0.0,
        )
        self._save_file_state()
        if hasattr(self, "_mark_results_stale"):
            self._mark_results_stale("noise", "bottom", "schools", "integration", "real_sed")
        self._apply_noise_params(automatic=getattr(self, "_noise_enabled", None) is True)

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

    def _on_variable_selected(self, display_name: str):
        # 变量列表显示 "Sv (原始)"，缓存 key 是 "Sv"
        key = self._display_to_key.get(display_name, display_name)
        data = self._variable_cache.get(key)
        if data is not None:
            if hasattr(self, "plot_card"):
                corrected = key == "Sv_corrected"
                with QSignalBlocker(self.variable_list):
                    self.variable_list.setCurrentRow(1 if corrected else 0)
                self.plot_card.set_sv_variable(corrected)
            self.echogram.set_data(data)
            self._set_canvas_has_data(True)

    # ═══════════════════════════════════════════════════════
    # 撤销/重做
    # ═══════════════════════════════════════════════════════

    def _restore_noise_mask(self, mask):
        """恢复手动噪声 mask，并同步重新计算依赖的去噪结果。"""
        self._noise_mask_manual = mask.copy() if mask is not None else None
        self.echogram.set_noise_mask(self._noise_mask_manual)
        self._save_file_state()
        if hasattr(self, "_mark_results_stale"):
            self._mark_results_stale("noise", "bottom", "schools", "integration", "real_sed")
        self._apply_noise_params(automatic=getattr(self, "_noise_enabled", None) is True)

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
        had_stack = bool(self._undo_stack)
        echogram = getattr(self, "echogram", None)
        while self._undo_stack:
            action_type, data = self._undo_stack.pop()
            if action_type == "noise_mask":
                current = (
                    self._noise_mask_manual.copy()
                    if self._noise_mask_manual is not None
                    else None
                )
                self._redo_stack.append(("noise_mask", current))
                InteractionMixin._restore_noise_mask(self, data)
                self.statusbar.set_status(T("undo"))
                return
            if isinstance(action_type, str) and action_type.startswith("line:"):
                line_id = action_type.split(":", 1)[1]
                current = (
                    echogram.get_lines().get(line_id)
                    if echogram is not None and hasattr(echogram, "get_lines")
                    else None
                )
                if echogram is not None and hasattr(echogram, "_undo_line"):
                    if echogram._undo_line(line_id=line_id, _notify=False):
                        self._redo_stack.append(
                            (action_type, current.copy() if current is not None else None)
                        )
                        self.statusbar.set_status(T("undo"))
                        return
        if not had_stack and echogram is not None and hasattr(echogram, "_undo_line"):
            active_id = getattr(echogram, "_active_line_id", None)
            current = (
                echogram.get_lines().get(active_id)
                if active_id is not None and hasattr(echogram, "get_lines")
                else None
            )
            if echogram._undo_line(_notify=False):
                if active_id is not None:
                    self._redo_stack.append(
                        (f"line:{active_id}", current.copy() if current is not None else None)
                    )
                self.statusbar.set_status(T("undo"))

    def _redo(self):
        had_stack = bool(self._redo_stack)
        echogram = getattr(self, "echogram", None)
        while self._redo_stack:
            action_type, data = self._redo_stack.pop()
            if action_type == "noise_mask":
                current = (
                    self._noise_mask_manual.copy()
                    if self._noise_mask_manual is not None
                    else None
                )
                self._undo_stack.append(("noise_mask", current))
                InteractionMixin._restore_noise_mask(self, data)
                self.statusbar.set_status(T("redo"))
                return
            if isinstance(action_type, str) and action_type.startswith("line:"):
                line_id = action_type.split(":", 1)[1]
                current = (
                    echogram.get_lines().get(line_id)
                    if echogram is not None and hasattr(echogram, "get_lines")
                    else None
                )
                if echogram is not None and hasattr(echogram, "_redo_line"):
                    if echogram._redo_line(line_id=line_id, _notify=False):
                        self._undo_stack.append(
                            (action_type, current.copy() if current is not None else None)
                        )
                        self.statusbar.set_status(T("redo"))
                        return
        if not had_stack and echogram is not None and hasattr(echogram, "_redo_line"):
            active_id = getattr(echogram, "_active_line_id", None)
            current = (
                echogram.get_lines().get(active_id)
                if active_id is not None and hasattr(echogram, "get_lines")
                else None
            )
            if echogram._redo_line(_notify=False):
                if active_id is not None:
                    self._undo_stack.append(
                        (f"line:{active_id}", current.copy() if current is not None else None)
                    )
                self.statusbar.set_status(T("redo"))

    # ═══════════════════════════════════════════════════════
    # 视图
    # ═══════════════════════════════════════════════════════

    def _reset_view(self):
        self.echogram.reset_view()

    def _fit_view(self):
        self.echogram.reset_view()

    def _clear_noise_regions(self):
        if self._noise_mask_manual is None:
            return
        self._undo_stack.append(("noise_mask", self._noise_mask_manual.copy()))
        self._redo_stack.clear()
        InteractionMixin._restore_noise_mask(self, None)
        self.statusbar.set_status(T("msg_noise_cleared"))

    def _clear_schools(self):
        if self._schools_mask is None and self._schools_df is None:
            return
        self._schools_mask = None
        self._schools_df = None
        self.echogram.set_school_mask(None)
        self._save_file_state()
        self.statusbar.set_status(T("msg_schools_cleared"))
        self._refresh_workbench()

    # ═══════════════════════════════════════════════════════
    # 导出
    # ═══════════════════════════════════════════════════════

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

        if "excel" in formats:
            schools = self._schools_df if content.get("schools") else None
            from src.core.export import export_to_excel
            target = output_dir / "results.xlsx"
            _run_export(
                target,
                lambda t=target: export_to_excel(
                    schools, grid_df if content.get("grid") else None, t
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

    def _export_schools(self):
        if self._schools_df is None or self._schools_df.empty:
            QMessageBox.warning(self, T("dialog_warning"), T("msg_detect_schools_first"))
            return
        if not self._ensure_result_exportable("schools"):
            return
        path, _ = QFileDialog.getSaveFileName(self, T("menu_export_schools"), "", "CSV (*.csv)")
        if path:
            from src.core.export import export_schools_to_csv
            try:
                export_schools_to_csv(self._schools_df, path)
                self.statusbar.set_status(f"{T('export_school_list')}: {path}")
            except Exception as exc:
                logger.exception("导出鱼群清单失败: %s", path)
                msg = T("msg_export_failed", errors=f"{path}: {exc}")
                QMessageBox.critical(self, T("dialog_error"), msg)
                if hasattr(self, "_append_error_message"):
                    self._append_error_message(msg)
                self.statusbar.set_status(msg.splitlines()[0])

    # ═══════════════════════════════════════════════════════
    # 其他
    # ═══════════════════════════════════════════════════════

    def _show_about(self):
        QMessageBox.about(self, T("about_title"),
            T("about_html")
        )

    def _on_worker_error(self, msg):
        self._run_all_chain = False
        self.statusbar.hide_progress()
        self.statusbar.set_status(f"{T('dialog_error')}: {msg}")
        QMessageBox.critical(self, T("dialog_processing_error"), msg)

