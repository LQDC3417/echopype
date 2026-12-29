"""逐目标 TS 声图。仅使用逻辑像素和 QPainter，不创建第二个 GL 上下文。"""

import numpy as np
from matplotlib import colormaps
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QWidget

from src.gui.i18n import T
from src.gui.plot_card import ProbeCard
from src.viz.echogram_viewport import EchogramViewport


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
            return f"{value:.{places}f}{suffix}" if np.isfinite(value) else "--"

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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(240, 150)
        self._cmap_name, self._vmin, self._vmax = "viridis", -70., -20.
        self._init_viewport("TS (dB)")
        self.probe = SedProbeCard(self)
        self._pan_start = None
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
        # 保留 xarray 的惰性切片，悬停只取一个位置。
        if coord is not None and "channel" in coord.dims:
            coord = coord.isel(channel=0)
        self._depth = coord

    def _depth_at(self, ping, sample):
        coord = self._depth
        if coord is None:
            return np.nan
        if "ping_time" in coord.dims:
            coord = coord.isel(ping_time=ping)
        return float(coord[sample].values) if 0 <= sample < coord.size else np.nan

    def set_single_targets(self, targets_df):
        self._hit = None
        self.probe.hide()
        self._targets = targets_df
        self.legend.update()
        if targets_df is None or targets_df.empty:
            self._ping = self._sample = self._ts = np.empty(0)
        else:
            names = ("ping_idx", "sample_idx", "ts_db")
            if "ping_idx_center" in targets_df:
                names = ("ping_idx_center", "depth_idx_center", "ts_db")
            self._ping, self._sample, self._ts = (
                targets_df.reindex(columns=names).to_numpy(dtype=float, na_value=np.nan).T
            )
        self.count_changed.emit(len(self._ping))
        if self._hover_pos is not None:
            self._update_hover(self._hover_pos)
        self.update()

    def set_colormap(self, name="viridis", vmin=-70., vmax=-20.):
        if name not in colormaps or not vmin < vmax:
            raise ValueError("Invalid TS color scale")
        self._cmap_name, self._vmin, self._vmax = name, vmin, vmax
        self.legend.refresh_layout()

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
            color = colors.get(key) or ("#159879" if key == "surface" else "#C08717")
            self._paths[key] = (path, QColor(color))
        self.update()

    def _visible_points(self):
        x, y = self._data_to_screen(self._ping, self._sample)
        rect = self._plot_rect()
        valid = ((x >= 0) & (x < rect.width()) & (y >= 0) & (y < rect.height())
                 & np.isfinite(self._ts))
        return x, y, np.flatnonzero(valid)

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
                style = Qt.DashLine if key == "surface" else Qt.SolidLine
                painter.setPen(QPen(color, 1.5, style))
                painter.drawPath(transform.map(path))
            x, y, indices = self._visible_points()
            scale = (self._ts[indices] - self._vmin) / (self._vmax - self._vmin)
            colors = colormaps[self._cmap_name](np.clip(scale, 0, 1), bytes=True)
            painter.setPen(QPen(QColor(21, 36, 55, 185), 1))
            for i, rgba in zip(indices, colors):
                painter.setBrush(QColor(*rgba.tolist()))
                painter.drawEllipse(QPointF(x[i], y[i]), 4, 4)
            if self._hit is not None:
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor("#0D5978"), 1.5))
                painter.drawEllipse(QPointF(x[self._hit], y[self._hit]), 7, 7)
            self._draw_linked_crosshair(painter)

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
            x, y, indices = self._visible_points()
            if indices.size:
                d2 = (x[indices] - pos.x()) ** 2 + (y[indices] - pos.y()) ** 2
                nearest = d2.argmin()
                if d2[nearest] <= 12 ** 2:
                    self._hit = int(indices[nearest])
            target = {}
            if self._hit is not None:
                target = self._targets.iloc[self._hit]
                ping, sample = self._ping[self._hit], self._sample[self._hit]
            ping = min(round(ping), self._n_pings - 1)
            depth = target.get("depth_m", np.nan)
            if not np.isfinite(depth):
                depth = self._depth_at(ping, min(round(sample), self._n_samples - 1))
            self.probe.show_at(pos, ping, depth, target)
        if self._hit != previous:
            self.update()

    def mousePressEvent(self, event):
        if event.button() in (Qt.LeftButton, Qt.MiddleButton) and self._plot_rect().contains(
            event.position().toPoint()
        ):
            self._pan_start = event.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        pos = event.position()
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
        self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, event):
        self.reset_view()
