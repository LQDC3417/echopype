"""OpenGL Echogram 渲染器

高性能 echogram 渲染，支持缩放、平移、叠加层与框选交互。
依赖: PyOpenGL, matplotlib, numpy, PySide6

数据约定 (参照 Echoview):
- Sv 数据: (n_pings, n_samples) — ping 为横轴(X), range_sample 为纵轴(Y)
- 纹理: (n_samples, n_pings, 4) — 转置后上传
- 屏幕坐标: X=ping (左→右), Y=depth (上=表面, 下=水底)
- 独立 X/Y 缩放, 自动保持数据纵横比
"""

import logging
from pathlib import Path

import numpy as np
from OpenGL.GL import (
    GL_BLEND,
    GL_CLAMP_TO_EDGE,
    GL_CLIENT_VERTEX_ARRAY_BIT,
    GL_COLOR_BUFFER_BIT,
    GL_DEPTH_BUFFER_BIT,
    GL_FLOAT,
    GL_LINE_SMOOTH,
    GL_LINE_SMOOTH_HINT,
    GL_LINE_STIPPLE,
    GL_LINE_STRIP,
    GL_LINEAR,
    GL_LINES,
    GL_MAX_TEXTURE_SIZE,
    GL_MODELVIEW,
    GL_NEAREST,
    GL_NICEST,
    GL_ONE,
    GL_ONE_MINUS_SRC_ALPHA,
    GL_PROJECTION,
    GL_QUADS,
    GL_RGBA,
    GL_SCISSOR_TEST,
    GL_SRC_ALPHA,
    GL_TEXTURE_2D,
    GL_TEXTURE_MAG_FILTER,
    GL_TEXTURE_MIN_FILTER,
    GL_TEXTURE_WRAP_S,
    GL_TEXTURE_WRAP_T,
    GL_UNPACK_ALIGNMENT,
    GL_UNSIGNED_BYTE,
    GL_VERTEX_ARRAY,
    glBegin,
    glBindTexture,
    glBlendFuncSeparate,
    glClear,
    glClearColor,
    glColor4f,
    glDeleteTextures,
    glDisable,
    glDrawArrays,
    glEnable,
    glEnableClientState,
    glEnd,
    glGenTextures,
    glGetIntegerv,
    glHint,
    glLineStipple,
    glLineWidth,
    glLoadIdentity,
    glMatrixMode,
    glOrtho,
    glPixelStorei,
    glPopClientAttrib,
    glPopMatrix,
    glPushClientAttrib,
    glPushMatrix,
    glScissor,
    glTexCoord2f,
    glTexImage2D,
    glTexParameteri,
    glTranslatef,
    glVertex2f,
    glVertexPointer,
    glViewport,
)

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QMenu, QToolTip

from src.core.lines import default_line_color
from src.gui.toolbars import MouseMode
from src.viz.color_lut import color_indices, color_lut
from src.viz.echogram_viewport import (
    DEFAULT_GRID_ALPHA, MAX_GRID_ALPHA, SURFACE_DASH_LENGTH, EchogramViewport,
)

logger = logging.getLogger(__name__)


class EchogramRenderer(EchogramViewport, QOpenGLWidget):
    """OpenGL Echogram 渲染器"""

    hover_changed = Signal(object)  # 图区内的局部坐标，离开图区为 None
    mouse_moved = Signal(float, float)  # (ping_index, sample_index)
    region_selected = Signal(float, float, float, float)
    line_edited = Signal(str, object)  # line_id, sample-index values
    line_undo_recorded = Signal(str, object)  # line_id, snapshot copy
    line_undone = Signal(str, object)  # line_id, redo snapshot copy
    line_redone = Signal(str, object)  # line_id, undo snapshot copy
    bottom_line_edited = Signal(object)  # np.ndarray — 编辑后的底线
    sv_at_cursor = Signal(float, float, float)  # (ping, depth, sv_value)
    surface_line_requested = Signal()  # 右键请求设置表线
    analysis_region_requested = Signal()
    analysis_region_toggle = Signal(bool)  # 分析区域限定开关
    re_detect_bottom = Signal()  # 重新检测底部
    update_bottom_requested = Signal()  # 手动更新/保存当前底线
    display_settings_requested = Signal()
    noise_removal_requested = Signal()
    school_detection_requested = Signal()
    integration_requested = Signal()
    real_sed_requested = Signal()
    file_page_requested = Signal(int)  # delta: -1=上一页, +1=下一页
    data_changed = Signal()
    zoom_changed = Signal(float, float)  # 相对于全图的 X/Y 倍率

    cursor_data_moved = Signal(float, float)
    cursor_left = Signal()
    lines_changed = Signal()
    targets_changed = Signal(object)
    MAX_TEX_SIZE_FALLBACK = 16384  # GPU 查询失败时的保底值

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 200)

        # 数据: (n_pings, n_samples)
        self._sv_data = None
        self._noise_mask = None
        self._bottom_line = None  # (n_pings,) sample indices
        self._surface_line = None  # float — 表线深度(in sample index units)
        self._named_lines: dict[str, np.ndarray] = {}
        self._named_line_colors: dict[str, str] = {}
        self._active_line_id = "bottom"
        self._school_mask = None
        self._target_vertices = None
        self._single_targets = None  # np.ndarray (N, 2) — ping_idx, sample_idx
        self._overlay_visibility = {
            "noise": True,
            "bottom": True,
            "school": True,
            "grid": True,
        }

        # 网格叠加
        self._grid_cells = None   # 每个单元含裁剪包围框及逐段的 ping、sample 边界
        self._grid_values = None  # np.ndarray — 每格的着色值（如 mean_sv）
        self._grid_vmin = -70.0
        self._grid_vmax = -20.0
        self._grid_colors_cache = None   # 缓存的颜色数组 (N, 3) RGB
        self._grid_colors_dirty = True   # 颜色缓存是否需要更新
        self._grid_alpha = DEFAULT_GRID_ALPHA
        self._show_grid_labels = True
        self._grid_meta = None           # {"n_cells", "vmin", "vmax", "color_by"}
        self._grid_drawn_cells = 0       # 本帧实际绘制的单元数（诊断）

        # ??????????
        self._preview_line_color = (1.0, 0.5, 0.0, 0.8)  # ??
        self._preview_line_width = 2.0

        # ??????
        self._draw_precision = 1.0  # ???????1.0?????
        self._smooth_window_size = 5  # ??????
        self._enable_smoothing = True  # ????????



        # 鼠标模式
        self._mouse_mode = MouseMode.NAVIGATE

        # 底线编辑状态
        self._bottom_editing = False
        self._bottom_drawing = False  # 是否正在按住左键绘制
        self._pending_stroke_undo = False
        self._bottom_draw_points = []  # 手绘模式收集的点 [(ping, sample), ...]
        self._bottom_undo_stack = []  # ????????????
        self._bottom_redo_stack = []  # ?????????????
        self._line_undo_stacks: dict[str, list[np.ndarray]] = {}
        self._line_redo_stacks: dict[str, list[np.ndarray]] = {}
        self._max_undo_steps = 50  # ??????


        # 颜色映射
        self._cmap_name = "viridis"
        self._vmin = -70.0
        self._vmax = -20.0

        # 纹理
        self._texture_id = 0
        self._noise_tex = self._school_tex = 0
        self._noise_tex_dirty = self._school_tex_dirty = True
        self._texture_dirty = True
        self._tex_w = 0
        self._tex_h = 0
        self._downsample_x = 1
        self._downsample_y = 1

        self._max_tex_size = self.MAX_TEX_SIZE_FALLBACK  # initializeGL 后更新为 GPU 真实值

        # 鼠标状态
        self._panning = False
        self._pan_start = None
        self._selecting = False
        self._select_start = None
        self._select_end = None

        # 通道信息叠加
        self._channel_text = ""
        self._analysis_region_enabled = False
        self._file_seams = []
        self._show_overlay_text = True
        self._init_viewport()

    def _emit_prev_page(self):
        self.file_page_requested.emit(-1)

    def _emit_next_page(self):
        self.file_page_requested.emit(1)

    # ── 数据设置 ──────────────────────────────────────────────

    def set_data(self, sv_data: np.ndarray) -> None:
        if self._sv_data is not None and self._sv_data.shape != sv_data.shape:
            self._file_seams = []
        self._sv_data = sv_data.astype(np.float32)
        self._n_pings = sv_data.shape[0]
        self._n_samples = sv_data.shape[1]
        self._texture_dirty = True
        self.data_changed.emit()
        self._fit_to_view()
        self.legend.update()
        self.update()

    def set_file_sources(self, sources, times) -> None:
        """按排序后的来源变更位置标记接缝，变量切换不改变接缝。"""
        self._file_seams = []
        if sources is not None and len(sources) == self._n_pings:
            for i in np.flatnonzero(np.asarray(sources)[1:] != np.asarray(sources)[:-1]) + 1:
                label = f"{Path(str(sources[i - 1])).name} → {Path(str(sources[i])).name}\n{times[i]}"
                self._file_seams.append((int(i), label))
        self.update()

    def get_data(self) -> np.ndarray | None:
        """返回当前显示变量，供区域检查读取。"""
        return self._sv_data

    def set_noise_mask(self, mask) -> None:
        if mask is None:
            self._noise_mask = None
        else:
            self._noise_mask = mask.astype(bool)
        self._noise_tex_dirty = True
        self.update()

    def set_bottom_line(self, bottom: np.ndarray | None) -> None:
        if bottom is None:
            self._bottom_line = None
            self._named_lines.pop("bottom", None)
        else:
            self._bottom_line = np.asarray(bottom, dtype=np.float32).copy()
            self._named_lines["bottom"] = self._bottom_line.copy()
        self.lines_changed.emit()
        self.update()

    def set_lines(
        self,
        lines: dict[str, np.ndarray],
        *,
        colors: dict[str, str] | None = None,
    ) -> None:
        """设置所有可见线段；保留 surface/bottom 旧接口的同步行为。"""
        self._named_lines = {key: np.asarray(value, dtype=np.float32).copy() for key, value in lines.items()}
        self._named_line_colors = {
            key: str(value)
            for key, value in (colors or {}).items()
            if key in self._named_lines
        }
        self._bottom_line = self._named_lines.get("bottom")
        surface = self._named_lines.get("surface")
        self._surface_line = float(surface[0]) if surface is not None and len(surface) else None
        current_ids = set(self._named_lines)
        self._line_undo_stacks = {
            key: filtered
            for key, value in self._line_undo_stacks.items()
            if key in current_ids
            and (filtered := [
                arr for arr in value
                if np.asarray(arr).ndim == 1 and len(arr) == len(self._named_lines[key])
            ])
        }
        self._line_redo_stacks = {
            key: filtered
            for key, value in self._line_redo_stacks.items()
            if key in current_ids
            and (filtered := [
                arr for arr in value
                if np.asarray(arr).ndim == 1 and len(arr) == len(self._named_lines[key])
            ])
        }
        self.lines_changed.emit()
        self.update()

    def clear_line_history(self) -> None:
        """清空渲染器内所有线段撤销/重做及绘制临时状态。"""
        self._line_undo_stacks.clear()
        self._line_redo_stacks.clear()
        self._bottom_undo_stack.clear()
        self._bottom_redo_stack.clear()
        self._bottom_draw_points.clear()
        self._bottom_editing = False
        self._bottom_drawing = False
        self._pending_stroke_undo = False

    def get_line_history(
        self,
    ) -> tuple[dict[str, list[np.ndarray]], dict[str, list[np.ndarray]]]:
        """返回各线段撤销/重做栈的深拷贝。"""
        undo_map = {
            key: [np.asarray(arr, dtype=np.float32).copy() for arr in stack]
            for key, stack in self._line_undo_stacks.items()
            if stack
        }
        redo_map = {
            key: [np.asarray(arr, dtype=np.float32).copy() for arr in stack]
            for key, stack in self._line_redo_stacks.items()
            if stack
        }
        return undo_map, redo_map

    def set_line_history(
        self,
        undo_stacks: dict[str, list[np.ndarray]] | None = None,
        redo_stacks: dict[str, list[np.ndarray]] | None = None,
    ) -> None:
        """恢复与当前线段集合及长度匹配的撤销/重做历史。"""
        self.clear_line_history()
        for source, target in (
            (undo_stacks or {}, self._line_undo_stacks),
            (redo_stacks or {}, self._line_redo_stacks),
        ):
            for key, stack in source.items():
                line_id = str(key)
                current = self._named_lines.get(line_id)
                if current is None:
                    continue
                expected_len = len(current)
                if self._n_pings > 0 and expected_len != self._n_pings:
                    continue
                valid = []
                for item in stack or ():
                    arr = np.asarray(item, dtype=np.float32)
                    if arr.ndim == 1 and len(arr) == expected_len:
                        valid.append(arr.copy())
                if valid:
                    target[line_id] = valid[-self._max_undo_steps:]

    def get_lines(self) -> dict[str, np.ndarray]:
        return {key: value.copy() for key, value in self._named_lines.items()}

    def set_active_line(self, line_id: str) -> None:
        """选择绘制目标；选择本身不会修改线段。"""
        self._active_line_id = str(line_id)

    def get_bottom_line(self) -> np.ndarray | None:
        """获取当前底线数据（只读副本）"""
        if self._bottom_line is None:
            return None
        return self._bottom_line.copy()

    def set_surface_line(self, depth_samples: float) -> None:
        """设置表线深度（sample index 单位），None 表示关闭"""
        self._surface_line = depth_samples
        if depth_samples is None:
            self._named_lines.pop("surface", None)
        else:
            count = max(1, self._n_pings)
            self._named_lines["surface"] = np.full(count, depth_samples, dtype=np.float32)
        self.lines_changed.emit()
        self.update()

    def set_school_mask(self, mask) -> None:
        if mask is None:
            self._school_mask = None
        else:
            self._school_mask = mask.astype(bool)
        self._school_tex_dirty = True
        self.update()

    def set_grid_data(self, grid_df, ds_Sv=None, color_by: str = "mean_Sv") -> None:
        """设置 ESU/积分网格叠加数据。

        Parameters
        ----------
        grid_df : pd.DataFrame
            含 ping_start/end 与 depth_start/end 或 depth_lo/hi；着色列如 mean_Sv / abc
        ds_Sv : xr.Dataset, optional
            用于将深度米转换为 sample index
        color_by : str
            着色指标列名（自动兼容 mean_Sv/mean_sv 大小写）
        """
        if grid_df is None or grid_df.empty:
            self.clear_grid_overlay()
            return

        # 列名兼容
        col = color_by
        if col not in grid_df.columns:
            for alt in (color_by.lower(), color_by.upper(), "mean_Sv", "mean_sv", "abc"):
                if alt in grid_df.columns:
                    col = alt
                    break
        depth_lo_col = "depth_lo" if "depth_lo" in grid_df.columns else "depth_start"
        depth_hi_col = "depth_hi" if "depth_hi" in grid_df.columns else "depth_end"

        sample_edges = None
        if ds_Sv is not None and ("depth" in ds_Sv or "echo_range" in ds_Sv):
            from src.core.utils import get_vertical_coords_2d

            coords = get_vertical_coords_2d(ds_Sv, require_physical=True)
            edges = np.unique(grid_df[[depth_lo_col, depth_hi_col]].to_numpy(dtype=float))
            # 每个剖面一次插值全部层界，保留小数 sample；共享坐标仅算一次。
            if coords.strides[0] == 0:
                coords = coords[:1]
            sample_edges = np.full((len(coords), len(edges)), np.nan)
            for ping, profile in enumerate(coords):
                indices = np.flatnonzero(np.isfinite(profile))
                if len(indices) < 2:
                    continue
                if profile[indices[0]] > profile[indices[-1]]:
                    indices = indices[::-1]
                sample_edges[ping] = np.interp(edges, profile[indices], indices)

        cells = []
        values = []
        for _, row in grid_df.iterrows():
            ping_start = int(row["ping_start"])
            ping_end = int(row["ping_end"])
            depth_lo = float(row.get(depth_lo_col, 0.0))
            depth_hi = float(row.get(depth_hi_col, self._n_samples))

            if sample_edges is None:
                if self._n_samples:
                    depth_hi = min(self._n_samples, depth_hi)
                if depth_hi <= max(0., depth_lo):
                    continue
                spans = [(ping_start, ping_end, max(0., depth_lo), depth_hi)]
            else:
                lo, hi = np.searchsorted(edges, [depth_lo, depth_hi])
                bounds = (sample_edges if len(sample_edges) == 1
                          else sample_edges[ping_start:ping_end])
                if not len(bounds):
                    continue
                bounds = np.sort(bounds[:, [lo, hi]], axis=1)
                # 仅合并层界相同的相邻 ping；短 ping 不借用其他 ping 的深度。
                changes = np.flatnonzero(np.any(bounds[1:] != bounds[:-1], axis=1)) + 1
                starts = np.r_[0, changes]
                ends = np.r_[changes, ping_end - ping_start]
                spans = [(ping_start + a, ping_start + b, *bounds[a])
                         for a, b in zip(starts, ends) if bounds[a, 1] > bounds[a, 0]]
            if not spans:
                continue

            cells.append({
                "ping_start": ping_start,
                "ping_end": ping_end,
                "sample_start": min(span[2] for span in spans),
                "sample_end": max(span[3] for span in spans),
                "spans": spans,
                "interval": int(row.get("interval", 0)),
                "layer": int(row.get("layer", 0)),
            })
            try:
                values.append(float(row[col]))
            except (TypeError, ValueError):
                values.append(np.nan)

        if not cells:
            self.clear_grid_overlay()
            return

        self._grid_cells = cells
        self._grid_values = np.array(values, dtype=np.float32)
        self._grid_label_fmt = col
        finite = self._grid_values[np.isfinite(self._grid_values)]
        if finite.size:
            self._grid_vmin = float(np.nanmin(finite))
            self._grid_vmax = float(np.nanmax(finite))
            if self._grid_vmin == self._grid_vmax:
                self._grid_vmax = self._grid_vmin + 1.0
        self._grid_meta = {
            "n_cells": len(cells),
            "vmin": self._grid_vmin,
            "vmax": self._grid_vmax,
            "color_by": col,
        }
        self._grid_colors_dirty = True
        self._overlay_visibility["grid"] = True
        self.update()

    def clear_grid_overlay(self) -> None:
        """清除网格叠加"""
        self._grid_cells = None
        self._grid_values = None
        self._grid_colors_cache = None
        self._grid_colors_dirty = True
        self._grid_meta = None
        self._grid_drawn_cells = 0
        self.update()

    def set_grid_alpha(self, alpha: float) -> None:
        """网格填充不透明度与显示面板共用 0–60% 范围。"""
        self._grid_alpha = min(MAX_GRID_ALPHA, max(0., float(alpha)))
        self.update()

    def set_grid_labels_visible(self, visible: bool) -> None:
        self._show_grid_labels = bool(visible)
        self.update()

    def grid_summary(self) -> dict | None:
        return dict(self._grid_meta) if self._grid_meta else None

    def set_single_targets(self, targets_df) -> None:
        """设置单体目标标记。

        Parameters
        ----------
        targets_df : pd.DataFrame or None
            单体目标检测结果，需含 ping_idx_center / depth_idx_center 列
        """
        self._target_vertices = None
        if targets_df is None or targets_df.empty:
            self._single_targets = None
        else:
            # 兼容两种列名：简化版 (ping_idx_center/depth_idx_center) 和真实 SED (ping_idx/sample_idx)
            if "ping_idx_center" in targets_df.columns:
                pings = np.asarray(targets_df["ping_idx_center"].values, dtype=np.float32)
                samples = np.asarray(targets_df["depth_idx_center"].values, dtype=np.float32)
            else:
                pings = np.asarray(targets_df["ping_idx"].values, dtype=np.float32)
                samples = np.asarray(targets_df["sample_idx"].values, dtype=np.float32)
                if self.target_grid is not None:
                    samples, _ = self.target_grid.map_samples(targets_df, pings, samples)
            self._single_targets = np.column_stack([pings, samples])
        self.targets_changed.emit(targets_df)
        self.update()

    def clear_single_targets(self) -> None:
        """清除单体目标标记"""
        self.set_single_targets(None)

    def set_colormap(self, name: str = "viridis", vmin: float = -70.0, vmax: float = -20.0) -> None:
        self._cmap_name = "gray" if name == "grayscale" else name
        self._vmin = vmin
        self._vmax = vmax
        self._texture_dirty = True
        self._layout_legend()
        self._resize_view()
        self.legend.update()
        self.update()

    def set_channel_info(self, text: str) -> None:
        """设置频率/通道信息叠加文字"""
        self._channel_text = text
        self.update()

    def set_mouse_mode(self, mode) -> None:
        # 支持 int 和 MouseMode 两种输入
        if isinstance(mode, int):
            mode = MouseMode(mode)
        self._mouse_mode = mode
        # 退出正在进行的编辑
        if mode != MouseMode.DRAW_BOTTOM:
            self._bottom_draw_points.clear()
            self._bottom_editing = False
            self._bottom_drawing = False
        self.setCursor(Qt.OpenHandCursor if mode == MouseMode.PAN else Qt.ArrowCursor)

    def set_overlay_visible(self, overlay: str, visible: bool) -> None:
        """只切换 overlay 的显示状态，保留已计算的结果缓存。"""
        if overlay not in self._overlay_visibility:
            raise ValueError(f"unknown overlay: {overlay}")
        self._overlay_visibility[overlay] = bool(visible)
        if overlay == "bottom":
            self.lines_changed.emit()
        self.update()

    def set_analysis_region_enabled(self, enabled: bool) -> None:
        """设置分析区域限定标志"""
        self._analysis_region_enabled = enabled
        self.update()


    def initializeGL(self) -> None:
        glClearColor(1.0, 1.0, 1.0, 1.0)
        glHint(GL_LINE_SMOOTH_HINT, GL_NICEST)

        self._texture_id = int(glGenTextures(1))
        self._texture_dirty = self._noise_tex_dirty = self._school_tex_dirty = True
        self.context().aboutToBeDestroyed.connect(self._release_textures)
        max_size = glGetIntegerv(GL_MAX_TEXTURE_SIZE)
        self._max_tex_size = int(max_size) if max_size else self.MAX_TEX_SIZE_FALLBACK

    def _release_textures(self):
        self.makeCurrent()
        try:
            glDeleteTextures([self._texture_id, self._noise_tex, self._school_tex])
            self._texture_id = self._noise_tex = self._school_tex = 0
        finally:
            self.doneCurrent()

    def resizeGL(self, w: int, h: int) -> None:
        ratio = self.devicePixelRatioF()
        glViewport(0, 0, round(w * ratio), round(h * ratio))

    def set_show_overlay_text(self, enabled: bool) -> None:
        self._show_overlay_text = bool(enabled)
        self.update()

    def paintGL(self) -> None:
        painter = QPainter(self)
        try:
            painter.beginNativePainting()
            try:
                glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
                # 掩膜可在没有当前 GL 上下文时清空，延迟到原生绘制阶段释放。
                if self._noise_tex and self._noise_mask is None:
                    glDeleteTextures([self._noise_tex])
                    self._noise_tex = 0
                if self._school_tex and self._school_mask is None:
                    glDeleteTextures([self._school_tex])
                    self._school_tex = 0
                if self._sv_data is None:
                    return
                labels = self._draw_native_scene()
            finally:
                # Qt 字形纹理与声图共用上下文，退出原生绘制前必须恢复上传和裁剪状态。
                glDisable(GL_BLEND)
                glDisable(GL_SCISSOR_TEST)
                glDisable(GL_TEXTURE_2D)
                glDisable(GL_LINE_STIPPLE)
                glDisable(GL_LINE_SMOOTH)
                glBindTexture(GL_TEXTURE_2D, 0)
                glPixelStorei(GL_UNPACK_ALIGNMENT, 4)
                painter.endNativePainting()

            painter.setClipRect(self._plot_rect())
            painter.setRenderHint(QPainter.TextAntialiasing)
            if labels:
                self._draw_grid_labels(painter, labels)
            if self._show_overlay_text:
                self._draw_overlay_text(painter)
            self._draw_linked_crosshair(painter)
        finally:
            painter.end()

    def _draw_native_scene(self):
        labels = []
        glEnable(GL_BLEND)
        # 声图底色不透明，叠加时保留目标 alpha，避免 Qt 合成窗口时重复混色。
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA)
        glEnable(GL_LINE_SMOOTH)
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        glOrtho(0, self.width(), self.height(), 0, -1, 1)
        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()

        rect = self._plot_rect()
        ratio = self.devicePixelRatioF()
        glEnable(GL_SCISSOR_TEST)
        glScissor(0, 0, round(rect.width() * ratio), round(rect.height() * ratio))
        self._draw_echogram_texture()

        # 网格叠加在 echogram 之上、底线/鱼群之下
        if self._grid_cells is not None and self._overlay_visibility.get("grid", True):
            labels = self._draw_grid_overlay()
        if self._noise_mask is not None and self._overlay_visibility["noise"]:
            self._draw_noise_overlay()
        if self._named_lines:
            self._draw_named_lines()
        if self._school_mask is not None and self._overlay_visibility["school"]:
            self._draw_school_overlay()
        if self._single_targets is not None:
            self._draw_single_targets()
        if self._selecting and self._select_start and self._select_end:
            self._draw_selection_rect()

        # 底线绘制预览
        if self._bottom_draw_points:
            self._draw_bottom_preview()

        self._draw_file_seams()
        return labels

    def _sv_to_rgba(self, ping_start: int = 0, ping_end: int = -1,
                    sample_start: int = 0, sample_end: int = -1, *,
                    step_x: int = 1, step_y: int = 1) -> np.ndarray:
        """Sv 数据 → RGBA 纹理数组。

        (n_pings, n_samples) → 转置 → (n_samples, n_pings, 4)
        仅转置，不做 flipud。OpenGL 纹理坐标 (0,0) 位于 quad 顶部，
        对应 sample=0（水面附近），纹理坐标 (1,1) 对应最深 sample。

        Parameters
        ----------
        ping_start, ping_end : int
            Ping 范围（用于视口裁剪）
        sample_start, sample_end : int
            Sample 范围（用于视口裁剪）
        """
        # 视口裁剪：仅处理可见区域
        if ping_end < 0:
            ping_end = self._n_pings
        if sample_end < 0:
            sample_end = self._n_samples

        # 边界检查
        ping_start = max(0, min(ping_start, self._n_pings))
        ping_end = max(ping_start, min(ping_end, self._n_pings))
        sample_start = max(0, min(sample_start, self._n_samples))
        sample_end = max(sample_start, min(sample_end, self._n_samples))

        # 先切片再映射。按一个 uint32 查表复制整个 RGBA，避免逐通道展开。
        values = self._sv_data[ping_start:ping_end:step_x, sample_start:sample_end:step_y]
        indices = color_indices(values, self._vmin, self._vmax)
        lut = color_lut(self._cmap_name).view(np.uint32).ravel()
        pixels = lut[indices]
        pixels[~np.isfinite(values)] = np.array([112, 119, 128, 255], np.uint8).view(np.uint32)[0]
        return np.ascontiguousarray(pixels.T).view(np.uint8).reshape(*pixels.T.shape, 4)

    def _upload_texture(self) -> None:
        if self._sv_data is None:
            return
        old_steps = self._downsample_x, self._downsample_y
        self._downsample_x = max(1, int(np.ceil(self._n_pings / self._max_tex_size)))
        self._downsample_y = max(1, int(np.ceil(self._n_samples / self._max_tex_size)))
        if old_steps != (self._downsample_x, self._downsample_y):
            self._noise_tex_dirty = self._school_tex_dirty = True
        rgba = self._sv_to_rgba(step_x=self._downsample_x, step_y=self._downsample_y)
        self._upload_rgba(self._texture_id, rgba)
        self._tex_h, self._tex_w = rgba.shape[:2]
        self._texture_dirty = False

    @staticmethod
    def _upload_rgba(texture, rgba):
        tex_h, tex_w = rgba.shape[:2]
        glBindTexture(GL_TEXTURE_2D, texture)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
        try:
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, tex_w, tex_h, 0,
                         GL_RGBA, GL_UNSIGNED_BYTE, rgba)
        finally:
            glPixelStorei(GL_UNPACK_ALIGNMENT, 4)

    def _draw_echogram_texture(self) -> None:
        if self._texture_dirty:
            self._upload_texture()
        self._draw_texture(self._texture_id)

    def _draw_texture(self, texture):
        glBindTexture(GL_TEXTURE_2D, texture)
        glEnable(GL_TEXTURE_2D)
        sx = self._offset_x
        sy = self._offset_y
        sw = self._n_pings * self._zoom_x
        sh = self._n_samples * self._zoom_y
        glColor4f(1.0, 1.0, 1.0, 1.0)
        glBegin(GL_QUADS)
        glTexCoord2f(0, 0)
        glVertex2f(sx, sy)
        glTexCoord2f(1, 0)
        glVertex2f(sx + sw, sy)
        glTexCoord2f(1, 1)
        glVertex2f(sx + sw, sy + sh)
        glTexCoord2f(0, 1)
        glVertex2f(sx, sy + sh)
        glEnd()
        glDisable(GL_TEXTURE_2D)

    # ── 坐标转换 ──────────────────────────────────────────────

    def _get_sv_at(self, ping: int, sample: int) -> float:
        if self._sv_data is None:
            return float('nan')
        if 0 <= ping < self._n_pings and 0 <= sample < self._n_samples:
            return float(self._sv_data[ping, sample])
        return float('nan')

    # ── 叠加层渲染 ────────────────────────────────────────────

    def _mask_rgba(self, mask, *, school=False):
        # 与 Sv 共用采样网格，鱼群的四邻域轮廓也只在掩膜更新时生成。
        active = np.ascontiguousarray(mask[::self._downsample_x, ::self._downsample_y].T)
        levels = active.astype(np.uint8)
        if school:
            pad = np.pad(active, 1)
            interior = pad[1:-1, :-2] & pad[1:-1, 2:] & pad[:-2, 1:-1] & pad[2:, 1:-1]
            levels[active & ~interior] = 2
            palette = [(0, 0, 0, 0), (255, 158, 26, 36), (255, 199, 51, 242)]
        else:
            palette = [(0, 0, 0, 0), (100, 116, 139, 108)]
        pixels = np.array(palette, np.uint8).view(np.uint32).ravel()[levels]
        return pixels.view(np.uint8).reshape(*levels.shape, 4)

    def _draw_noise_overlay(self):
        if self._noise_mask is None:
            return
        if self._noise_tex_dirty:
            self._noise_tex = self._noise_tex or int(glGenTextures(1))
            self._upload_rgba(self._noise_tex, self._mask_rgba(self._noise_mask))
            self._noise_tex_dirty = False
        self._draw_texture(self._noise_tex)

    def _draw_school_overlay(self):
        if self._school_mask is None:
            return
        if self._school_tex_dirty:
            self._school_tex = self._school_tex or int(glGenTextures(1))
            self._upload_rgba(self._school_tex, self._mask_rgba(self._school_mask, school=True))
            self._school_tex_dirty = False
        self._draw_texture(self._school_tex)

    def _draw_named_lines(self) -> None:
        """绘制当前可见命名线；颜色按稳定插入顺序分配。"""
        for index, (line_id, values) in enumerate(self._named_lines.items()):
            if line_id == "bottom" and not self._overlay_visibility["bottom"]:
                continue
            color = self._hex_color_to_rgba(self._named_line_colors.get(line_id))
            if color is None:
                color = self._hex_color_to_rgba(default_line_color(line_id, index))
            self._draw_named_line(values, color, dashed=line_id == "surface")

    @staticmethod
    def _hex_color_to_rgba(value: str | None) -> tuple[float, float, float, float] | None:
        if not value:
            return None
        text = str(value).lstrip("#")
        if len(text) != 6:
            return None
        try:
            rgb = tuple(int(text[index:index + 2], 16) / 255.0 for index in (0, 2, 4))
        except ValueError:
            return None
        return (*rgb, 1.0)

    def _draw_named_line(self, values: np.ndarray, color: tuple, *, dashed: bool = False) -> None:
        line = np.asarray(values, dtype=np.float32).reshape(-1)
        if line.size == 0:
            return
        if line.size == 1:
            indices = np.array([0, max(0, self._n_pings - 1)])
            samples = np.repeat(line, 2)
        else:
            indices = self._decimate_bottom_line(line)
            samples = line[indices]
        # 一次构建顶点，底衬和主线复用同一批坐标，缺测处断开。
        vertices = np.column_stack((self._offset_x + indices * self._zoom_x,
                                    self._offset_y + samples * self._zoom_y)).astype(np.float32)
        finite = np.isfinite(samples)
        edges = np.flatnonzero(np.diff(finite, prepend=False, append=False)).reshape(-1, 2)
        ratio = self.devicePixelRatioF()
        glPushClientAttrib(GL_CLIENT_VERTEX_ARRAY_BIT)
        try:
            glEnableClientState(GL_VERTEX_ARRAY)
            glVertexPointer(2, GL_FLOAT, 0, vertices)
            if dashed:
                glEnable(GL_LINE_STIPPLE)
                glLineStipple(max(1, round(SURFACE_DASH_LENGTH * ratio / 4)), 0x0F0F)
            for rgba, width in self._line_strokes(color, dashed):
                glColor4f(*rgba)
                glLineWidth(width * ratio)
                for start, end in edges:
                    glDrawArrays(GL_LINE_STRIP, int(start), int(end - start))
        finally:
            if dashed:
                glDisable(GL_LINE_STIPPLE)
            glPopClientAttrib()

    def _draw_bottom_line(self) -> None:
        """兼容旧调用方绘制 Bottom。"""
        if self._bottom_line is None:
            return
        self._draw_named_line(self._bottom_line, self._bottom_line_color)

    @staticmethod
    def _decimate_bottom_line(bottom: np.ndarray, max_points: int = 20_000) -> np.ndarray:
        """为显示抽样超长底线，保留端点和 NaN 断线边界。"""
        values = np.asarray(bottom)
        n = values.size
        if n <= max_points:
            return np.arange(n, dtype=np.int64)

        finite = np.isfinite(values)
        boundaries = np.flatnonzero(finite[1:] != finite[:-1]) + 1
        mandatory = np.unique(
            np.concatenate((np.array([0, n - 1], dtype=np.int64), boundaries, boundaries - 1))
        )
        if len(mandatory) >= max_points:
            selected = np.linspace(0, len(mandatory) - 1, max_points, dtype=np.int64)
            result = mandatory[selected]
            result[-1] = n - 1
            return np.unique(result)

        remaining = max_points - len(mandatory)
        sampled = np.linspace(0, n - 1, remaining, dtype=np.int64)
        return np.unique(np.concatenate((mandatory, sampled)))

    def _draw_surface_line(self) -> None:
        """兼容旧调用方绘制 Surface。"""
        if self._surface_line is not None:
            self._draw_named_line(np.array([self._surface_line]), self._surface_line_color,
                                  dashed=True)

    def _visible_grid_indices(self):
        """视口裁剪：只返回与绘图区相交的单元索引。"""
        width = self._plot_rect().width()
        height = max(1, self.height())
        # 数据坐标 → 屏幕：screen = offset + index * zoom；求数据范围
        # x: 0..n_pings → offset .. offset+n*zoom
        # 反解 ping 范围
        if self._zoom_x == 0 or self._zoom_y == 0:
            return range(len(self._grid_cells))
        ping_lo = (0 - self._offset_x) / self._zoom_x
        ping_hi = (width - self._offset_x) / self._zoom_x
        sample_lo = (0 - self._offset_y) / self._zoom_y
        sample_hi = (height - self._offset_y) / self._zoom_y
        # 重叠判定时 ping 与 sample 轴可能翻转（offset 后）
        x0, x1 = min(ping_lo, ping_hi), max(ping_lo, ping_hi)
        y0, y1 = min(sample_lo, sample_hi), max(sample_lo, sample_hi)
        out = []
        for i, cell in enumerate(self._grid_cells):
            if (cell["ping_end"] < x0 or cell["ping_start"] > x1
                    or cell["sample_end"] < y0 or cell["sample_start"] > y1):
                continue
            out.append(i)
        return out

    def _draw_grid_overlay(self):
        """绘制 ESU 网格：半透明填充 + 适配浅色底的描边 + 标签（视口裁剪）。"""
        if not self._grid_cells or self._grid_values is None:
            return

        if self._grid_colors_dirty or self._grid_colors_cache is None:
            self._build_grid_colors_cache()
        colors = self._grid_colors_cache
        if colors is None:
            return

        indices = self._visible_grid_indices()
        self._grid_drawn_cells = len(indices)
        if not indices:
            return

        alpha = self._grid_alpha

        glBegin(GL_QUADS)
        for i in indices:
            cell = self._grid_cells[i]
            r, g, b = colors[i]
            if not np.isfinite(self._grid_values[i]):
                continue
            glColor4f(r, g, b, alpha)
            for x0, x1, y0, y1 in self._grid_screen_spans(cell):
                glVertex2f(x0, y0)
                glVertex2f(x1, y0)
                glVertex2f(x1, y1)
                glVertex2f(x0, y1)
        glEnd()

        glColor4f(0.92, 0.95, 0.98, 0.55)
        glLineWidth(1.0)
        glBegin(GL_LINES)
        for i in indices:
            cell = self._grid_cells[i]
            for j, (x0, x1, y0, y1) in enumerate(self._grid_screen_spans(cell)):
                glVertex2f(x0, y0)
                glVertex2f(x1, y0)
                glVertex2f(x0, y1)
                glVertex2f(x1, y1)
                # 只描单元外沿，不在每个 ping 之间添加竖线。
                spans = cell["spans"]
                if j == 0 or spans[j - 1][1] != spans[j][0]:
                    glVertex2f(x0, y0)
                    glVertex2f(x0, y1)
                if j == len(spans) - 1 or spans[j][1] != spans[j + 1][0]:
                    glVertex2f(x1, y0)
                    glVertex2f(x1, y1)
        glEnd()

        return self._collect_grid_labels(indices) if self._show_grid_labels else []

    def _grid_screen_spans(self, cell):
        for p0, p1, s0, s1 in cell["spans"]:
            yield (self._offset_x + p0 * self._zoom_x, self._offset_x + p1 * self._zoom_x,
                   self._offset_y + s0 * self._zoom_y, self._offset_y + s1 * self._zoom_y)

    def _build_grid_colors_cache(self) -> None:
        """构建网格颜色缓存数组"""
        try:
            from matplotlib import colormaps
            cmap = colormaps[self._cmap_name]
        except (ImportError, AttributeError):
            from matplotlib import cm
            cmap = cm.get_cmap(self._cmap_name)

        span = self._grid_vmax - self._grid_vmin
        if span == 0:
            span = 1.0

        n = len(self._grid_cells)
        colors = np.zeros((n, 3), dtype=np.float32)

        for i, val in enumerate(self._grid_values):
            norm = np.clip((val - self._grid_vmin) / span, 0, 1)
            r, g, b, _ = cmap(norm)
            colors[i] = [r, g, b]

        self._grid_colors_cache = colors
        self._grid_colors_dirty = False

    def _collect_grid_labels(self, indices):
        """在足够大的网格单元内绘制指标数值标签（默认只画视口内单元）。"""
        min_cell_width = 48
        min_cell_height = 16

        labels_to_draw = []
        for i in indices:
            cell = self._grid_cells[i]
            # 在单元中点所在的有效剖面放标签，避免跨越缺测区或相邻层。
            center = (cell["ping_start"] + cell["ping_end"]) / 2
            span = next((s for s in cell["spans"] if s[0] <= center < s[1]), None)
            if span is None:
                continue
            cell_w = (cell["ping_end"] - cell["ping_start"]) * self._zoom_x
            cell_h = (span[3] - span[2]) * self._zoom_y

            if cell_w >= min_cell_width and cell_h >= min_cell_height:
                if not np.isfinite(self._grid_values[i]):
                    continue
                cx = self._offset_x + center * self._zoom_x
                cy = self._offset_y + (span[2] + span[3]) / 2 * self._zoom_y
                val = self._grid_values[i]
                labels_to_draw.append((cx, cy, val, cell_w, cell_h))

        return labels_to_draw

    @staticmethod
    def _draw_grid_labels(painter, labels):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor(255, 255, 255, 224))
        for cx, cy, val, cell_w, cell_h in labels:
            font = QFont("Consolas")
            font.setPixelSize(max(10, min(14, int(cell_h) - 5)))
            painter.setFont(font)
            text = f"{val:.1f}"
            bounds = painter.fontMetrics().boundingRect(text)
            if bounds.width() + 10 > cell_w or bounds.height() + 4 > cell_h:
                continue
            bounds.moveCenter(QPoint(round(cx), round(cy)))
            pill = bounds.adjusted(-5, -2, 5, 2)
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
            painter.setPen(QColor("#0F172A"))
            painter.drawText(bounds, Qt.AlignCenter | Qt.TextDontClip, text)
        painter.restore()

    def _draw_bottom_preview(self) -> None:
        """???????? ? ??????????"""
        if not self._bottom_draw_points:
            return

        # ??????????
        points = self._smooth_draw_points(self._bottom_draw_points, window_size=3)

        # ??????????????
        base_width = 2.0
        zoom_factor = min(self._zoom_x, self._zoom_y)
        line_width = base_width * min(2.0, max(0.5, zoom_factor * 0.5))

        # ???????????
        glColor4f(1.0, 0.5, 0.0, 0.8)
        glLineWidth(line_width)

        # ?????????
        glBegin(GL_LINE_STRIP)
        for ping, sample in points:
            x = self._offset_x + ping * self._zoom_x
            y = self._offset_y + sample * self._zoom_y
            glVertex2f(x, y)
        glEnd()

    def _draw_single_targets(self) -> None:
        """十字保持固定屏幕尺寸，仅缩放或更换数据时重建顶点。"""
        if self._single_targets is None:
            return
        zoom = self._zoom_x, self._zoom_y
        if self._target_vertices is None or self._target_zoom != zoom:
            offsets = np.array([[-3, 0], [3, 0], [0, -3], [0, 3]], np.float32)
            valid = self._single_targets[np.isfinite(self._single_targets).all(axis=1)]
            centers = valid * np.asarray(zoom, np.float32)
            self._target_vertices = (centers[:, None, :] + offsets).reshape(-1, 2)
            self._target_zoom = zoom
        vertices = self._target_vertices
        if not len(vertices):
            return
        ratio = self.devicePixelRatioF()
        glPushMatrix()
        glPushClientAttrib(GL_CLIENT_VERTEX_ARRAY_BIT)
        try:
            glTranslatef(self._offset_x, self._offset_y, 0)
            glEnableClientState(GL_VERTEX_ARRAY)
            glVertexPointer(2, GL_FLOAT, 0, vertices)
            glColor4f(15 / 255, 23 / 255, 42 / 255, .72)
            glLineWidth(2.6 * ratio)
            glDrawArrays(GL_LINES, 0, len(vertices))
            glColor4f(1., 241 / 255, 242 / 255, .95)
            glLineWidth(1.2 * ratio)
            glDrawArrays(GL_LINES, 0, len(vertices))
        finally:
            glPopClientAttrib()
            glPopMatrix()

    def _draw_selection_rect(self) -> None:
        if not (self._select_start and self._select_end):
            return
        x0, y0 = self._select_start
        x1, y1 = self._select_end
        glColor4f(0.2, 0.4, 1.0, 0.3)
        glBegin(GL_QUADS)
        glVertex2f(x0, y0)
        glVertex2f(x1, y0)
        glVertex2f(x1, y1)
        glVertex2f(x0, y1)
        glEnd()
        glColor4f(0.2, 0.4, 1.0, 0.8)
        glLineWidth(1.5)
        glBegin(GL_LINE_STRIP)
        glVertex2f(x0, y0)
        glVertex2f(x1, y0)
        glVertex2f(x1, y1)
        glVertex2f(x0, y1)
        glVertex2f(x0, y0)
        glEnd()

    # ── 鼠标交互 ──────────────────────────────────────────────

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self._plot_rect().contains(event.position().toPoint()):
            return
        sx, sy = float(event.position().x()), float(event.position().y())

        if event.button() == Qt.MiddleButton:
            self._panning = True
            self._pan_start = (sx, sy)
            self.setCursor(Qt.ClosedHandCursor)
            return

        if event.button() == Qt.LeftButton:
            if self._mouse_mode == MouseMode.PAN:
                self._panning = True
                self._pan_start = (sx, sy)
                self.setCursor(Qt.ClosedHandCursor)
            elif self._mouse_mode == MouseMode.NAVIGATE or self._mouse_mode == MouseMode.SELECT_NOISE or self._mouse_mode == MouseMode.INSPECT:
                self._selecting = True
                self._select_start = (sx, sy)
                self._select_end = (sx, sy)

            elif self._mouse_mode == MouseMode.DRAW_BOTTOM:
                # 开始自由手绘
                self._bottom_drawing = True
                self._bottom_editing = True
                # 仅在手绘真正应用时记录撤销快照，避免空点击或 Esc 产生幽灵记录
                self._pending_stroke_undo = True
                # 添加第一个绘制点
                px, py = self._screen_to_data(sx, sy)
                self._bottom_draw_points.append((px, py))
                self.setCursor(Qt.CrossCursor)
                self.update()

    def _update_hover(self, pos):
        if pos is None or self._sv_data is None or not self._plot_rect().contains(pos.toPoint()):
            if self._hover_pos is not None:
                self._hover_pos = None
                self.hover_changed.emit(None)
                self.cursor_left.emit()
            return
        self._hover_pos = pos
        x, y = self._screen_to_data(pos.x(), pos.y())
        self.cursor_data_moved.emit(x, y)
        self.mouse_moved.emit(x, y)
        self.sv_at_cursor.emit(x, y, self._get_sv_at(round(x), round(y)))
        self.hover_changed.emit(pos.toPoint())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        rect = self._plot_rect()
        if self._panning and self._pan_start:
            # 拖动时由 _emit_zoom 在新视口上读取一次，避免短暂显示平移前的值。
            self._hover_pos = pos
        else:
            self._update_hover(pos)
        if not rect.contains(pos.toPoint()) and not (self._panning or self._selecting or self._bottom_drawing):
            return
        sx = min(max(0., pos.x()), rect.width())
        sy = min(max(0., pos.y()), rect.height())
        if not (self._panning or self._selecting or self._bottom_drawing):
            seam = next((label for ping, label in self._file_seams
                         if abs(self._data_to_screen(ping, 0)[0] - sx) <= 5), None)
            if seam:
                QToolTip.showText(event.globalPosition().toPoint(), seam, self)
            else:
                QToolTip.hideText()

        # 自由手绘中 — 持续收集采样点
        if self._bottom_drawing and self._mouse_mode == MouseMode.DRAW_BOTTOM:
            px, py = self._screen_to_data(sx, sy)
            # 限制在数据范围内
            py = max(0, min(self._n_samples - 1, py))
            self._bottom_draw_points.append((px, py))
            self.update()
            return

        if self._panning and self._pan_start:
            dx = sx - self._pan_start[0]
            dy = sy - self._pan_start[1]
            self._offset_x += dx
            self._offset_y += dy
            self._pan_start = (sx, sy)
            self._constrain_view()
            self._emit_zoom()
            self.update()

        elif self._selecting:
            self._select_end = (sx, sy)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MiddleButton:
            self._panning = False
            self._pan_start = None
            self.setCursor(Qt.OpenHandCursor if self._mouse_mode == MouseMode.PAN else Qt.ArrowCursor)

        elif event.button() == Qt.LeftButton:
            if self._panning and self._mouse_mode == MouseMode.PAN:
                self._panning = False
                self._pan_start = None
                self.setCursor(Qt.OpenHandCursor)
                return

            # 自由手绘结束 — 应用绘制结果
            if self._bottom_drawing and self._mouse_mode == MouseMode.DRAW_BOTTOM:
                self._bottom_drawing = False
                self.setCursor(Qt.ArrowCursor)
                # 应用手绘到底线（分段替换）
                if self._bottom_draw_points:
                    self._apply_drawn_segment()
                return

            if self._selecting:
                self._selecting = False
                if self._select_start and self._select_end:
                    x0, y0 = self._screen_to_data(*self._select_start)
                    x1, y1 = self._screen_to_data(*self._select_end)
                    self.region_selected.emit(
                        min(x0, x1), min(y0, y1),
                        max(x0, x1), max(y0, y1),
                    )
                self._select_start = None
                self._select_end = None
                self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        # 双击不触发特殊行为（使用右键菜单完成绘制）
        pass

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            # ??????
            self._bottom_draw_points.clear()
            self._bottom_editing = False
            self._bottom_drawing = False
            self._pending_stroke_undo = False
            self.update()
        elif event.key() == Qt.Key_Z and event.modifiers() & Qt.ControlModifier:
            # Ctrl+Z ??????
            self._undo_line()
        elif event.key() == Qt.Key_Y and event.modifiers() & Qt.ControlModifier:
            # Ctrl+Y ??????
            self._redo_line()

    def contextMenuEvent(self, event) -> None:
        """Qt 右键事件 → 显示上下文菜单"""
        self._show_context_menu(event.pos())

    def _show_context_menu(self, pos) -> None:
        """显示右键菜单"""
        menu = QMenu(self)
        if not self._plot_rect().contains(pos):
            return
        from src.gui.icons import icon
        menu.addAction(icon("reset"), "重置视图", self.reset_view)
        menu.addAction(icon("fit"), "适应窗口", self._fit_to_view_and_update)
        menu.addSeparator()

        # ── 翻页 ──
        act_prev = menu.addAction(icon("prev"), "上一页")
        act_prev.triggered.connect(self._emit_prev_page)
        act_next = menu.addAction(icon("next"), "下一页")
        act_next.triggered.connect(self._emit_next_page)
        menu.addSeparator()

        # 显示当前位置信息
        sx, sy = float(pos.x()), float(pos.y())
        px, py = self._screen_to_data(sx, sy)
        ping_idx = round(px)
        sample_idx = round(py)
        sv_val = self._get_sv_at(ping_idx, sample_idx)
        if not np.isnan(sv_val):
            menu.addAction(f"Ping: {ping_idx} | Sample: {sample_idx} | Sv: {sv_val:.1f} dB").setEnabled(False)
            menu.addSeparator()

        # ── 表线 / 分析区域 ──
        menu.addAction(icon("ruler"), "设置表线深度...", lambda: self.surface_line_requested.emit())
        menu.addAction(icon("ruler"), "分析区域...", self.analysis_region_requested.emit)
        act_analysis = menu.addAction("限定分析区域（表线~底线）")
        act_analysis.setCheckable(True)
        act_analysis.setChecked(self._analysis_region_enabled)
        act_analysis.triggered.connect(
            lambda checked: self.analysis_region_toggle.emit(checked)
        )
        menu.addSeparator()

        data_menu = menu.addMenu("数据")
        data_menu.addAction("噪声去除...", self.noise_removal_requested.emit)
        data_menu.addAction("鱼群检测...", self.school_detection_requested.emit)
        data_menu.addAction("回声积分...", self.integration_requested.emit)
        data_menu.addAction("SED 单体目标检测...", self.real_sed_requested.emit)
        menu.addSeparator()

        menu.addAction(icon("bottom"), "重新检测底部", lambda: self.re_detect_bottom.emit())

        # ── 更新底线（有底线时始终可见）──
        if self._bottom_line is not None:
            menu.addAction(icon("save"), "更新底线", lambda: self.update_bottom_requested.emit())

        # ── 底线绘制模式菜单 ──
        if self._mouse_mode == MouseMode.DRAW_BOTTOM:
            menu.addSeparator()
            if self._bottom_draw_points:
                menu.addAction("完成绘制", self._finish_bottom_drawing)
                menu.addAction("清除绘制点", self._clear_bottom_drawing)
            if self._line_undo_stacks.get(self._active_line_id):
                menu.addAction(icon("undo"), "撤销 (Ctrl+Z)", lambda checked=False: self._undo_line())
            if self._line_redo_stacks.get(self._active_line_id):
                menu.addAction(icon("redo"), "重做 (Ctrl+Y)", lambda checked=False: self._redo_line())

        menu.exec_(self.mapToGlobal(pos))

    # ── 底线编辑 ──────────────────────────────────────────────

    def _save_line_undo(self) -> None:
        line = self._named_lines.get(self._active_line_id)
        if line is None:
            return
        snapshot = np.asarray(line, dtype=np.float32).copy()
        undo = self._line_undo_stacks.setdefault(self._active_line_id, [])
        undo.append(snapshot)
        if len(undo) > self._max_undo_steps:
            undo.pop(0)
        self._line_redo_stacks.setdefault(self._active_line_id, []).clear()
        self.line_undo_recorded.emit(self._active_line_id, snapshot.copy())

    def _undo_line(self, *, line_id: str | None = None, _notify: bool = True) -> bool:
        target_id = self._active_line_id if line_id is None else str(line_id)
        current = self._named_lines.get(target_id)
        undo = self._line_undo_stacks.get(target_id, [])
        if current is None or not undo:
            return False
        expected_len = len(current)
        if self._n_pings > 0 and expected_len != self._n_pings:
            return False
        snapshot = None
        while undo:
            candidate = np.asarray(undo.pop(), dtype=np.float32)
            if candidate.ndim == 1 and len(candidate) == expected_len:
                snapshot = candidate
                break
        if snapshot is None:
            return False
        redo_snapshot = np.asarray(current, dtype=np.float32).copy()
        redo = self._line_redo_stacks.setdefault(target_id, [])
        redo.append(redo_snapshot)
        if len(redo) > self._max_undo_steps:
            redo.pop(0)
        self._set_line_values_by_id(target_id, snapshot)
        self._bottom_draw_points.clear()
        self._bottom_editing = False
        self._bottom_drawing = False
        self._pending_stroke_undo = False
        self._emit_line_edited_by_id(target_id)
        if _notify:
            self.line_undone.emit(target_id, redo_snapshot.copy())
        self.update()
        return True

    def _redo_line(self, *, line_id: str | None = None, _notify: bool = True) -> bool:
        target_id = self._active_line_id if line_id is None else str(line_id)
        current = self._named_lines.get(target_id)
        redo = self._line_redo_stacks.get(target_id, [])
        if current is None or not redo:
            return False
        expected_len = len(current)
        if self._n_pings > 0 and expected_len != self._n_pings:
            return False
        snapshot = None
        while redo:
            candidate = np.asarray(redo.pop(), dtype=np.float32)
            if candidate.ndim == 1 and len(candidate) == expected_len:
                snapshot = candidate
                break
        if snapshot is None:
            return False
        undo_snapshot = np.asarray(current, dtype=np.float32).copy()
        undo = self._line_undo_stacks.setdefault(target_id, [])
        undo.append(undo_snapshot)
        if len(undo) > self._max_undo_steps:
            undo.pop(0)
        self._set_line_values_by_id(target_id, snapshot)
        self._bottom_draw_points.clear()
        self._bottom_editing = False
        self._bottom_drawing = False
        self._pending_stroke_undo = False
        self._emit_line_edited_by_id(target_id)
        if _notify:
            self.line_redone.emit(target_id, undo_snapshot.copy())
        self.update()
        return True

    def _set_line_values_by_id(self, line_id: str, values: np.ndarray) -> None:
        copied = np.asarray(values, dtype=np.float32).copy()
        self._named_lines[line_id] = copied
        if line_id == "bottom":
            self._bottom_line = copied
        elif line_id == "surface" and len(copied):
            self._surface_line = float(copied[0])
        self.lines_changed.emit()

    def _set_active_line_values(self, values: np.ndarray) -> None:
        self._set_line_values_by_id(self._active_line_id, values)

    def _emit_line_edited_by_id(self, line_id: str) -> None:
        values = self._named_lines[line_id].copy()
        self.line_edited.emit(line_id, values)
        if line_id == "bottom":
            self.bottom_line_edited.emit(values)

    def _emit_active_line_edited(self) -> None:
        self._emit_line_edited_by_id(self._active_line_id)

    def _save_bottom_undo(self) -> None:
        """兼容旧 Bottom 编辑 API。"""
        self._save_line_undo()

    def _undo_bottom(self) -> None:
        self._undo_line()

    def _redo_bottom(self) -> None:
        self._redo_line()

    def _smooth_draw_points(self, points, window_size=None):
        """???????????????"""
        # ???????????
        if window_size is None:
            window_size = self._smooth_window_size

        # ?????????????????
        if not self._enable_smoothing:
            return points

        # ????????????
        adjusted_window = max(3, int(window_size * self._draw_precision))

        if len(points) < adjusted_window:
            return points

        # ??????????
        smoothed = []
        for i in range(len(points)):
            # ??????
            start = max(0, i - adjusted_window // 2)
            end = min(len(points), i + adjusted_window // 2 + 1)

            # ??????????
            avg_ping = sum(p[0] for p in points[start:end]) / (end - start)
            avg_sample = sum(p[1] for p in points[start:end]) / (end - start)
            smoothed.append((avg_ping, avg_sample))

        return smoothed

    def _apply_drawn_segment(self):
        """????????????????"""
        if not self._bottom_draw_points:
            self._pending_stroke_undo = False
            return

        # ???????????????
        points = self._smooth_draw_points(self._bottom_draw_points, window_size=5)

        if len(points) < 2:
            self._bottom_draw_points.clear()
            self._pending_stroke_undo = False
            return

        # ??????? Ping ??
        pings = [p[0] for p in points]
        ping_min = max(0, round(min(pings)))
        ping_max = min(self._n_pings - 1, round(max(pings)))

        if ping_min > ping_max:
            self._bottom_draw_points.clear()
            self._pending_stroke_undo = False
            return

        if self._pending_stroke_undo:
            self._pending_stroke_undo = False
            self._save_line_undo()

        # ????????????
        active_values = self._named_lines.get(self._active_line_id)
        if active_values is None or len(active_values) != self._n_pings:
            active_values = np.full(self._n_pings, np.nan, dtype=np.float32)
            self._set_active_line_values(active_values)

        # ????? ping ??
        sorted_points = sorted(points, key=lambda p: p[0])

        # ????????????????
        for ping_idx in range(ping_min, ping_max + 1):
            # ?? ping_idx ????????????
            left = None
            right = None
            for i, (p, s) in enumerate(sorted_points):
                if p <= ping_idx:
                    left = (p, s, i)
                if p >= ping_idx and right is None:
                    right = (p, s, i)

            if left is not None and right is not None:
                if left[2] == right[2]:
                    # ????
                    active_values[ping_idx] = left[1]
                else:
                    # ????
                    t = (ping_idx - left[0]) / max(1e-6, right[0] - left[0])
                    active_values[ping_idx] = left[1] + t * (right[1] - left[1])
            elif left is not None:
                active_values[ping_idx] = left[1]
            elif right is not None:
                active_values[ping_idx] = right[1]

        # ?????
        self._bottom_draw_points.clear()
        self._bottom_editing = False

        # ??????
        self._set_active_line_values(active_values)
        self._emit_active_line_edited()
        self.update()

    def _finish_bottom_drawing(self):
        """完成手绘底线（右键菜单调用）"""
        if self._bottom_draw_points:
            self._apply_drawn_segment()

    def _clear_bottom_drawing(self):
        """清除当前绘制点"""
        self._bottom_draw_points.clear()
        self._bottom_editing = False
        self._bottom_drawing = False
        self._pending_stroke_undo = False
        self.update()

    def _draw_overlay_text(self, painter):
        font = QFont(self.font())
        font.setPointSize(10)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#0F172A"))

        y = 22
        if self._channel_text:
            painter.drawText(10, y, self._channel_text)
            y += 20
        if self._cmap_name:
            painter.drawText(10, y, f"Colormap: {self._cmap_name}  [{self._vmin:.0f}, {self._vmax:.0f}] dB")

    def _fit_to_view_and_update(self):
        self._fit_to_view()
        self.update()

    # ── 视图控制 ──────────────────────────────────────────────

    def _draw_file_seams(self):
        rect = self._plot_rect()
        glDisable(GL_TEXTURE_2D)
        glColor4f(1., 1., 1., 0.9)
        glLineWidth(1.5)
        glEnable(GL_LINE_STIPPLE)
        glLineStipple(2, 0x00FF)
        glBegin(GL_LINES)
        for ping, _ in self._file_seams:
            x, _ = self._data_to_screen(ping, 0)
            if 0 <= x < rect.width():
                glVertex2f(x, 0)
                glVertex2f(x, rect.height())
        glEnd()
        glDisable(GL_LINE_STIPPLE)

    def reset_view(self) -> None:
        self._selecting = False
        self._select_start = None
        self._select_end = None
        self._fit_to_view()
        self.update()
