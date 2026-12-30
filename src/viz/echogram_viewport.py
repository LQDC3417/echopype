"""Sv 和 TS 共用的采样坐标、缩放、滚动及联动游标。"""

from math import isclose

from PySide6.QtCore import QEvent, QPointF, QRect, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPen, QWheelEvent
from PySide6.QtWidgets import QScrollBar

from src.core.lines import DEFAULT_LINE_COLORS
from src.viz.color_legend import ColorLegend

DEFAULT_BOTTOM_WIDTH = 2.4
DEFAULT_SURFACE_WIDTH = 1.8
DEFAULT_GRID_ALPHA = 0.16
MAX_GRID_ALPHA = 0.60
LINE_WIDTH_RANGE = (1.0, 4.0)
SURFACE_DASH_LENGTH = 8


class EchogramViewport:
    _SCROLL_UNITS = 1_000_000

    def _init_viewport(self, unit_label="Sv (dB)"):
        self._surface_line_color = QColor(DEFAULT_LINE_COLORS[0]).getRgbF()
        self._bottom_line_color = QColor(DEFAULT_LINE_COLORS[1]).getRgbF()
        self._bottom_line_width = DEFAULT_BOTTOM_WIDTH
        self._surface_line_width = DEFAULT_SURFACE_WIDTH
        self.target_grid = None
        self._linked_crosshair = None
        self._n_pings = self._n_samples = 0
        self._zoom_x = self._zoom_y = 1.
        self._offset_x = self._offset_y = 0.
        self._view_size = None
        self._hover_pos = None
        self.legend = ColorLegend(self, unit_label=unit_label)
        self.vertical_scrollbar = QScrollBar(Qt.Vertical, self)
        self.vertical_scrollbar.setObjectName("echogramScroll")
        self.vertical_scrollbar.setFixedWidth(12)
        self.vertical_scrollbar.hide()
        self.vertical_scrollbar.valueChanged.connect(self._scroll_vertical)
        for child in (self.legend, self.vertical_scrollbar):
            child.installEventFilter(self)
        self._layout_legend()

        # 启用鼠标追踪（用于悬停检测）
        self.setMouseTracking(True)

    def set_line_widths(self, bottom: float, surface: float) -> None:
        low, high = LINE_WIDTH_RANGE
        self._bottom_line_width = min(high, max(low, float(bottom)))
        self._surface_line_width = min(high, max(low, float(surface)))
        self.update()

    def _line_strokes(self, color, dashed):
        """按逻辑像素定义底衬和主线，避免两幅声图随缩放改变线宽。"""
        if dashed:
            width = self._surface_line_width
            halo = (15 / 255, 23 / 255, 42 / 255, .50), width + 1.4
        else:
            width = self._bottom_line_width
            halo = (1., 1., 1., .72), width + 1.8
        return halo, (color, width)

    def get_view_state(self):
        """归一化边界，独立于两块画布各自的像素尺寸。"""
        return (*self.get_view_ratio(), *self.get_vertical_view_ratio())

    def set_view_state(self, start, end, top, bottom):
        if not self._n_pings or not self._n_samples:
            return
        if not (0 <= start < end <= 1 and 0 <= top < bottom <= 1):
            raise ValueError("Invalid echogram viewport")
        if all(isclose(a, b, abs_tol=1e-12, rel_tol=0) for a, b in
               zip(self.get_view_state(), (start, end, top, bottom))):
            return
        # 先留出滚动条，再从归一化范围计算绝对倍率，避免反复联动积累偏移。
        self.vertical_scrollbar.setHidden(bool(top == 0 and bottom == 1))
        rect = self._plot_rect()
        width = rect.width() / (end - start)
        height = rect.height() / (bottom - top)
        self._zoom_x, self._zoom_y = width / self._n_pings, height / self._n_samples
        self._offset_x, self._offset_y = -start * width, -top * height
        self._emit_zoom()
        self.update()

    def set_linked_crosshair(self, ping_idx=None, sample_idx=None):
        point = None if ping_idx is None or sample_idx is None else (ping_idx, sample_idx)
        if point != self._linked_crosshair:
            self._linked_crosshair = point
            self.update()

    def _draw_linked_crosshair(self, painter):
        if self._linked_crosshair is None:
            return
        x, y = self._data_to_screen(*self._linked_crosshair)
        rect = self._plot_rect()
        # 浅色底线配深色虚线，在白底和深色回波上均可读。
        for color, style in ((QColor(255, 255, 255, 210), Qt.SolidLine),
                             (QColor(27, 43, 61, 210), Qt.DashLine)):
            painter.setPen(QPen(color, 1, style))
            painter.drawLine(QPointF(x, 0), QPointF(x, rect.height()))
            painter.drawLine(QPointF(0, y), QPointF(rect.width(), y))

    def _plot_rect(self):
        bar = self.vertical_scrollbar
        inset = self.legend.width() + (0 if bar.isHidden() else bar.width())
        return QRect(0, 0, max(1, self.width() - inset), max(1, self.height()))

    def _layout_legend(self, width=None):
        if width is None:
            width = self.legend.preferred_width(self.height())
        self.legend.setGeometry(max(1, self.width() - width), 0, width, self.height())
        bar = self.vertical_scrollbar
        bar.setGeometry(self.legend.x() - bar.width(), 0, bar.width(), self.height())

    def resizeEvent(self, event):
        self._layout_legend()
        self._resize_view()
        super().resizeEvent(event)

    def _resize_view(self):
        if self._n_pings and self._n_samples:
            rect = self._plot_rect()
            # 第一次显示时 Qt 的 oldSize 可能为 (-1, -1)，使用实际适配过的尺寸。
            if self._view_size is None:
                self._fit_to_view()
                return
            old_width, old_height = self._view_size
            self._zoom_x *= rect.width() / max(1, old_width)
            self._offset_x *= rect.width() / max(1, old_width)
            self._zoom_y *= rect.height() / max(1, old_height)
            self._offset_y *= rect.height() / max(1, old_height)
            self._constrain_view()
            self._emit_zoom()

    def _data_to_screen(self, ping_idx: float, sample_idx: float) -> tuple:
        sx = self._offset_x + ping_idx * self._zoom_x
        sy = self._offset_y + sample_idx * self._zoom_y
        return sx, sy

    def _screen_to_data(self, sx: float, sy: float) -> tuple:
        px = (sx - self._offset_x) / self._zoom_x
        py = (sy - self._offset_y) / self._zoom_y
        return px, py

    def wheelEvent(self, event: QWheelEvent) -> None:
        pos = event.position()
        if not self._n_pings or not self._n_samples or not self._plot_rect().contains(pos.toPoint()):
            event.accept()
            return
        sx, sy = float(pos.x()), float(pos.y())
        data_x, data_y = self._screen_to_data(sx, sy)
        # 高精度滚轮按实际步长缩放，零增量不能被误判为缩小。
        steps = event.angleDelta().y() / 120
        if not steps:
            steps = event.pixelDelta().y() / 120
        if not steps:
            event.accept()
            return
        factor = 1.05 ** max(-20, min(20, steps))
        rect = self._plot_rect()
        fit_x, fit_y = rect.width() / self._n_pings, rect.height() / self._n_samples
        self._zoom_x = min(max(fit_x, self._zoom_x * factor), max(fit_x, 100.0))
        self._zoom_y = min(max(fit_y, self._zoom_y * factor), max(fit_y, 100.0))
        self._offset_x = sx - data_x * self._zoom_x
        self._offset_y = sy - data_y * self._zoom_y
        self._constrain_view()
        self._emit_zoom()
        self.update()
        event.accept()

    def enterEvent(self, event):
        super().enterEvent(event)
        self._update_hover(event.position())

    def leaveEvent(self, event):
        self._update_hover(None)
        super().leaveEvent(event)

    def eventFilter(self, watched, event):
        # 进入子控件时父窗口不一定收到 Leave。
        if event.type() == QEvent.Enter and watched in (self.legend, self.vertical_scrollbar):
            self._update_hover(None)
        return super().eventFilter(watched, event)

    def _fit_to_view(self) -> None:
        if self._n_pings == 0 or self._n_samples == 0:
            return
        self.vertical_scrollbar.hide()
        rect = self._plot_rect()
        self._zoom_x = rect.width() / self._n_pings
        self._zoom_y = rect.height() / self._n_samples
        self._offset_x = self._offset_y = 0.0
        self._emit_zoom()

    def _constrain_view(self):
        if not self._n_pings or not self._n_samples:
            return
        rect = self._plot_rect()
        self._zoom_x = max(rect.width() / self._n_pings, self._zoom_x)
        self._zoom_y = max(rect.height() / self._n_samples, self._zoom_y)
        self._offset_x = min(0., max(rect.width() - self._n_pings * self._zoom_x, self._offset_x))
        self._offset_y = min(0., max(rect.height() - self._n_samples * self._zoom_y, self._offset_y))

    def _emit_zoom(self):
        if self._n_pings and self._n_samples:
            self._sync_vertical_scrollbar()
            rect = self._plot_rect()
            self._view_size = (rect.width(), rect.height())
            self.zoom_changed.emit(self._zoom_x * self._n_pings / rect.width(),
                                   self._zoom_y * self._n_samples / rect.height())

            if self._hover_pos is not None:
                self._update_hover(self._hover_pos)

    def get_vertical_view_ratio(self) -> tuple[float, float]:
        height = self._n_samples * self._zoom_y
        # 抵消全图适配与窗口缩放乘除带来的浮点尾差。
        if height <= self.height() + 1e-8:
            return 0., 1.
        return max(0., -self._offset_y / height), min(1., (self.height() - self._offset_y) / height)

    def set_vertical_view_ratio(self, start: float, end: float) -> None:
        """和横向导航一样，只平移到目标中心，不改变缩放。"""
        if not self._n_samples:
            return
        self._offset_y = (self.height() - (start + end) * self._zoom_y * self._n_samples) / 2
        self._constrain_view()
        self._emit_zoom()
        self.update()

    def _sync_vertical_scrollbar(self):
        bar = self.vertical_scrollbar
        start, end = self.get_vertical_view_ratio()
        hidden = (start, end) == (0., 1.)
        if hidden != bar.isHidden():
            bar.setHidden(hidden)
            self._constrain_view()  # 收起滚动条后也要覆盖新增的画布宽度
        page = max(1, round((end - start) * self._SCROLL_UNITS))
        with QSignalBlocker(bar):
            bar.setRange(0, self._SCROLL_UNITS - page)
            bar.setPageStep(page)
            bar.setSingleStep(max(1, page // 20))
            bar.setValue(round(start * self._SCROLL_UNITS))

    def _scroll_vertical(self, value):
        start, end = self.get_vertical_view_ratio()
        span = end - start
        # 按实际可滚动范围换算，保证两个端点没有舍入残差。
        top = value / max(1, self.vertical_scrollbar.maximum()) * (1 - span)
        self.set_vertical_view_ratio(top, top + span)

    def get_view_ratio(self) -> tuple:
        """返回当前可见 ping 范围比例 (start, end)，取值 [0,1]。

        用于底部缩略图滑块绘制视口矩形。
        """
        if self._n_pings == 0:
            return (0.0, 1.0)
        ww = self._plot_rect().width()
        start = -self._offset_x / self._zoom_x / self._n_pings
        end = (ww - self._offset_x) / self._zoom_x / self._n_pings
        start = max(0.0, min(1.0, start))
        end = max(start, min(1.0, end))
        return (start, end)

    def set_view_ratio(self, start: float, end: float) -> None:
        """根据滑块位置设置可见 ping 范围。

        保持当前 zoom 不变，只调整 offset_x 使 [start, end] 范围居中于视图。
        """
        if self._n_pings == 0 or self._zoom_x <= 0:
            return
        ww = self._plot_rect().width()
        # 目标：可见区域中心对应 [start,end] 的中心
        center_ping = ((start + end) / 2) * self._n_pings
        self._offset_x = ww / 2 - center_ping * self._zoom_x
        self._constrain_view()
        self._emit_zoom()
        self.update()

    def get_ping_count(self) -> int:
        return self._n_pings
