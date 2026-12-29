"""逐目标 TS 声图。仅使用逻辑像素和 QPainter，不创建第二个 GL 上下文。"""

import numpy as np
import pandas as pd
from matplotlib import colormaps
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QWidget

from src.core.lines import default_line_color
from src.gui.i18n import T
from src.gui.plot_card import ProbeCard
from src.viz.color_lut import color_indices, color_lut
from src.viz.cursor_coordinates import coordinate_array, depth_at
from src.viz.echogram_viewport import SURFACE_DASH_LENGTH, EchogramViewport


class SedProbeCard(ProbeCard):
    def __init__(self, parent):
        super().__init__(parent)
        self.values = []
        for i, key in enumerate(("probe_ping", "probe_depth", "sed_ts", "sed_angles", "sed_norm")):
            label, value = self._row(self.layout(), i)
            label.setText(T(key))
            self.values.append(value)

    def show_at(self, pos, ping, depth, target):
        def field(key, suffix="", places=2):
            value = target.get(key, np.nan)
            if pd.isna(value) or not np.isfinite(value):
                return "--"
            return f"{value:.{places}f}{suffix}"

        values = (
            f"#{ping:,}",
            f"{depth:.2f} m" if np.isfinite(depth) else "--",
            field("ts_db", " dB", 1),
            field("alongship_deg", "°") + " / " + field("athwartship_deg", "°"),
            field("norm_pulse"),
        )
        for label, text in zip(self.values, values):
            label.setText(text)
        self.place(pos.toPoint())


class SedEchogramRenderer(EchogramViewport, QWidget):
    zoom_changed = Signal(float, float)
    cursor_data_moved = Signal(float, float)
    cursor_left = Signal()
    display_settings_requested = Signal()
    count_changed = Signal(int)
    targets_selected = Signal(object, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(240, 150)
        self._cmap_name, self._vmin, self._vmax = "viridis", -70., -20.
        self._init_viewport("TS (dB)")
        self.probe = SedProbeCard(self)
        self._pan_start = None
        self._box_mode = False
        self._box_start = self._box_end = None
        self._hit = None
        self._depth = None
        self._paths = {}
        self.set_single_targets(None)
        self.setCursor(Qt.OpenHandCursor)

    def set_data_shape(self, n_pings, n_samples):
        if (self._n_pings, self._n_samples) == (n_pings, n_samples):
            return
        self._update_hover(None)
        self.set_linked_crosshair()
        self._n_pings, self._n_samples = n_pings, n_samples
        self._depth = None
        self._paths.clear()
        self.set_single_targets(None)
        self.vertical_scrollbar.hide()
        self.reset_view()
        self.legend.update()

    def reset_view(self):
        self._fit_to_view()
        self.update()

    def get_data(self):
        return self._targets if self._n_pings and self._n_samples else None

    def set_depth_coordinates(self, coord):
        self._depth = coordinate_array(coord, depth=True)

    def _depth_at(self, ping, sample):
        return depth_at(self._depth, ping, sample)

    def set_single_targets(self, targets_df):
        self._hit = None
        self.probe.hide()
        self._targets = targets_df
        self.legend.update()
        self._box_start = self._box_end = None
        if targets_df is None or targets_df.empty:
            self._ping = self._sample = self._ts = self._start = self._end = np.empty(0)
        else:
            names = ("ping_idx", "sample_idx")
            if "ping_idx_center" in targets_df:
                names = ("ping_idx_center", "depth_idx_center")
            fields = (*names, "ts_db", "sample_start", "sample_end", "pulse_len")
            self._ping, self._sample, self._ts, start, end, length = (
                targets_df.reindex(columns=fields).to_numpy(dtype=float, na_value=np.nan).T
            )
            # 旧项目只有脉宽时，以峰值为中心保留完整宽度（含两端采样点）。
            valid = np.isfinite(start) & np.isfinite(end) & (end >= start)
            half = np.where(np.isfinite(length) & (length >= 1), (length - 1) / 2, 0)
            self._start = np.where(valid, start, self._sample - half)
            self._end = np.where(valid, end, self._sample + half)
            if self.target_grid is not None and "ping_idx_center" not in targets_df:
                peak, scale = self.target_grid.map_samples(targets_df, self._ping, self._sample)
                self._start = peak + (self._start - self._sample - .5) * scale + .5
                self._end = peak + (self._end - self._sample + .5) * scale - .5
                self._sample = peak
        self._geometry_key = None
        self._cache_colors()
        self.count_changed.emit(len(self._ping))
        if self._hover_pos is not None:
            self._update_hover(self._hover_pos)
        self.update()

    def set_colormap(self, name="viridis", vmin=-70., vmax=-20.):
        if name not in colormaps or not vmin < vmax:
            raise ValueError("Invalid TS color scale")
        if (self._cmap_name, self._vmin, self._vmax) == (name, vmin, vmax):
            return
        self._cmap_name, self._vmin, self._vmax = name, vmin, vmax
        self._cache_colors()
        self.legend.refresh_layout()
        self.update()

    def _cache_colors(self):
        lut = color_lut(self._cmap_name)
        indices = color_indices(self._ts, self._vmin, self._vmax)
        self._rgba = lut.view(np.uint32).ravel()[indices]
        palette = [QBrush(QColor(*row)) for row in lut.tolist()]
        self._colors = [palette[i] for i in indices]
        self._pulse_layer = None

    def set_lines(self, lines, colors):
        # 路径只在线段变化时构建。缺失值处断开，平移缩放只改变变换矩阵。
        self._paths.clear()
        for key, values in lines.items():
            path = QPainterPath()
            connected = False
            if len(values) == 1:
                values = np.repeat(values, self._n_pings)
            for ping, sample in enumerate(values):
                if np.isfinite(sample):
                    (path.lineTo if connected else path.moveTo)(ping, float(sample))
                    connected = True
                else:
                    connected = False
            color = colors.get(key) or default_line_color(key, len(self._paths))
            self._paths[key] = (path, QColor(color))
        self.update()

    def _ensure_geometry(self):
        rect = self._plot_rect()
        key = (self._zoom_x, self._zoom_y, self._offset_x, self._offset_y,
               rect.size(), self.devicePixelRatioF())
        if key == self._geometry_key:
            return
        self._geometry_key = key
        self._pulse_layer = None
        # 以采样点为中心，两端各含半个采样；绘图、命中和选区共用逻辑像素。
        self._x, self._y = self._data_to_screen(self._ping, (self._start + self._end) / 2)
        self._half_w = max(1.5, self._zoom_x / 2)
        self._half_h = np.maximum(1.5, (self._end - self._start + 1) * self._zoom_y / 2)
        self._visible = np.flatnonzero(
            np.isfinite(self._ts) & np.isfinite(self._sample)
            & (self._x + self._half_w >= 0) & (self._x - self._half_w < rect.width())
            & (self._y + self._half_h >= 0) & (self._y - self._half_h < rect.height())
        )

    def _pulse_rect(self, i):
        return QRectF(self._x[i] - self._half_w, self._y[i] - self._half_h[i],
                      2 * self._half_w, 2 * self._half_h[i])

    def _paint_minimum_bars(self, image, dpr):
        # 全图下数万条脉冲常全部缩至 3×3。一次写入同尺寸的带边框色块，
        # 避免逐目标调用 Qt；图像边缘仅裁剪超出画布的部分。
        ids = self._visible
        size = round(3 * dpr) + 1
        offsets = np.arange(size)[:, None]
        x = np.floor((self._x[ids] - 1.5) * dpr).astype(int)
        y = np.floor((self._y[ids] - 1.5) * dpr).astype(int)
        cols = np.clip(x + offsets, 0, image.width() - 1)
        rows = np.clip(y + offsets, 0, image.height() - 1) * image.width()
        pixels = np.frombuffer(image.bits(), np.uint32)
        border = np.array([21, 36, 55, 190], np.uint8).view(np.uint32)[0]
        # 只遍历固定小色块的偏移，各目标同时写入，不展开 N×宽×高 的索引。
        for row in rows:
            pixels[row + cols[0]] = pixels[row + cols[-1]] = border
        for col in cols[1:-1]:
            pixels[rows[0] + col] = pixels[rows[-1] + col] = border
        colors = self._rgba[ids]
        for row in rows[1:-1]:
            for col in cols[1:-1]:
                pixels[row + col] = colors

    def _build_pulse_layer(self):
        dpr = self.devicePixelRatioF()
        image = QImage(self._plot_rect().size() * dpr, QImage.Format_RGBA8888)
        image.setDevicePixelRatio(dpr)
        image.fill(Qt.transparent)
        if self._half_w == 1.5 and np.all(self._half_h[self._visible] == 1.5):
            self._paint_minimum_bars(image, dpr)
            return image
        with QPainter(image) as layer:
            layer.setPen(QPen(QColor(21, 36, 55, 190), 1))
            for i in self._visible:
                bar = self._pulse_rect(i)
                layer.setBrush(self._colors[i])
                layer.drawRect(bar)
                if bar.height() >= 5:
                    peak = self._offset_y + self._sample[i] * self._zoom_y
                    layer.drawLine(QPointF(bar.left(), peak), QPointF(bar.right(), peak))
        return image

    def _draw_pulses(self, painter):
        self._ensure_geometry()
        # 游标和选框频繁刷新时只合成已缓存的脉冲层。
        if self._pulse_layer is None:
            self._pulse_layer = self._build_pulse_layer()
        painter.drawImage(0, 0, self._pulse_layer)
        if self._hit is not None:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor("#0D5978"), 1.5))
            painter.drawRect(self._pulse_rect(self._hit).adjusted(-1, -1, 1, 1))

    def paintEvent(self, event):
        with QPainter(self) as painter:
            rect = self._plot_rect()
            painter.setClipRect(rect)
            painter.fillRect(rect, QColor("#FFFFFF"))
            painter.setPen(QColor("#EDF1F5"))
            for i in range(1, 6):
                x = round(i * rect.width() / 6)
                painter.drawLine(x, 0, x, rect.height())
            for i in range(1, 4):
                y = round(i * rect.height() / 4)
                painter.drawLine(0, y, rect.width(), y)
            if not self._n_pings or not self._n_samples:
                return
            painter.setRenderHint(QPainter.Antialiasing)
            transform = QTransform(self._zoom_x, 0, 0, self._zoom_y, self._offset_x, self._offset_y)
            for key, (path, color) in self._paths.items():
                screen_path = transform.map(path)
                dashed = key == "surface"
                for rgba, width in self._line_strokes(color.getRgbF(), dashed):
                    pen = QPen(QColor.fromRgbF(*rgba), width)
                    if dashed:
                        # Qt 虚线长度以笔宽为单位，换算后两层虚线的间隙完全对齐。
                        pen.setCapStyle(Qt.FlatCap)
                        pen.setDashPattern([SURFACE_DASH_LENGTH / width] * 2)
                    painter.setPen(pen)
                    painter.drawPath(screen_path)
            painter.setRenderHint(QPainter.Antialiasing, False)
            self._draw_pulses(painter)
            self._draw_linked_crosshair(painter)
            if self._box_start is not None:
                painter.setBrush(QColor(11, 110, 153, 35))
                painter.setPen(QPen(QColor("#0B6E99"), 1))
                painter.drawRect(QRectF(self._box_start, self._box_end).normalized())

    def _hit_at(self, pos):
        self._ensure_geometry()
        ids = self._visible
        dx = np.abs(self._x[ids] - pos.x())
        dy = np.abs(self._y[ids] - pos.y())
        for pad in (0, 7):
            candidates = np.flatnonzero((dx <= self._half_w + pad)
                                        & (dy <= self._half_h[ids] + pad))
            if candidates.size:
                nearest = np.argmin(dx[candidates] ** 2 + dy[candidates] ** 2)
                return int(ids[candidates[nearest]])

    def _update_hover(self, pos):
        previous = self._hit
        self._hit = None
        if (not self._n_pings or not self._n_samples or pos is None
                or not self._plot_rect().contains(pos.toPoint())):
            self._hover_pos = None
            self.probe.hide()
            self.cursor_left.emit()
        else:
            self._hover_pos = pos
            ping, sample = self._screen_to_data(pos.x(), pos.y())
            self.cursor_data_moved.emit(ping, sample)
            self._hit = self._hit_at(pos)
            target = {}
            if self._hit is not None:
                target = self._targets.iloc[self._hit]
                ping, sample = self._ping[self._hit], self._sample[self._hit]
            ping = min(round(ping), self._n_pings - 1)
            depth = target.get("depth_m", np.nan)
            if pd.isna(depth) or not np.isfinite(depth):
                depth = self._depth_at(ping, min(round(sample), self._n_samples - 1))
            self.probe.show_at(pos, ping, depth, target)
        if self._hit != previous:
            self.update()

    def set_box_mode(self, enabled):
        self._box_mode = enabled
        self.setCursor(Qt.CrossCursor if enabled else Qt.OpenHandCursor)

    def _select_box(self, box):
        box = box.normalized().intersected(QRectF(self._plot_rect()))
        if min(box.width(), box.height()) < 4 or not self._n_pings or not self._n_samples:
            return
        self._ensure_geometry()
        ids = self._visible
        selected = ids[(self._x[ids] + self._half_w >= box.left())
                       & (self._x[ids] - self._half_w <= box.right())
                       & (self._y[ids] + self._half_h[ids] >= box.top())
                       & (self._y[ids] - self._half_h[ids] <= box.bottom())]
        p0, s0 = self._screen_to_data(box.left(), box.top())
        p1, s1 = self._screen_to_data(box.right(), box.bottom())
        p0, p1 = max(0, round(p0)), min(self._n_pings - 1, round(p1))
        s0, s1 = max(0, round(s0)), min(self._n_samples - 1, round(s1))
        # 逐 ping 的深度坐标可能不同，汇总框内有效物理深度，不把样本号当成米。
        low = high = np.nan
        if self._depth is not None:
            depth = self._depth
            if depth.ndim == 2:
                depth = depth[p0:p1 + 1]
            depth = depth[..., s0:s1 + 1]
            valid = np.isfinite(depth)
            if depth.size and valid.all():
                low, high = float(depth.min()), float(depth.max())
            elif valid.any():
                low = float(np.min(depth, where=valid, initial=np.inf))
                high = float(np.max(depth, where=valid, initial=-np.inf))
        frame = pd.DataFrame() if self._targets is None else self._targets.iloc[selected].copy()
        if self._depth is not None and len(selected):
            if "depth_m" not in frame:
                frame["depth_m"] = np.nan
            missing = frame["depth_m"].isna().to_numpy()
            if missing.any():
                frame.loc[missing, "depth_m"] = [
                    self._depth_at(round(self._ping[i]), round(self._sample[i]))
                    for i in selected[missing]
                ]
        self.targets_selected.emit(frame, dict(ping_start=p0, ping_end=p1,
                                               depth_min=low, depth_max=high))

    def mousePressEvent(self, event):
        if event.button() in (Qt.LeftButton, Qt.MiddleButton) and self._plot_rect().contains(
            event.position().toPoint()
        ):
            if event.button() == Qt.LeftButton and (
                self._box_mode or event.modifiers() & Qt.ShiftModifier
            ):
                self._update_hover(None)
                self._box_start = self._box_end = event.position()
                self.setCursor(Qt.CrossCursor)
                return
            self._pan_start = event.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self._box_start is not None:
            self._box_end = pos
            self.update()
            return
        if self._pan_start is None:
            self._update_hover(pos)
            return
        delta = pos - self._pan_start
        self._pan_start = self._hover_pos = pos
        self._offset_x += delta.x()
        self._offset_y += delta.y()
        self._constrain_view()
        self._emit_zoom()
        self.update()

    def mouseReleaseEvent(self, event):
        self._pan_start = None
        self.set_box_mode(self._box_mode)
        if self._box_start is not None and event.button() == Qt.LeftButton:
            box = QRectF(self._box_start, event.position())
            self._box_start = self._box_end = None
            self.update()
            self._select_box(box)

    def mouseDoubleClickEvent(self, event):
        self.reset_view()
