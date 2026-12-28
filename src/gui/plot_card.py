"""绘图卡片：标题栏 + 深度标尺 + 声学图 + ping 标尺 + 探针浮卡。

标尺只读渲染器的视图参数（offset/zoom/样本数），不改动渲染逻辑。
"""

import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QSizePolicy, QVBoxLayout, QWidget,
)

from src.core.utils import get_vertical_coords
from src.gui.i18n import T

# 昼光配色
_MUTED = "#475569"
_RULE = "#E2E8F0"
_PAPER = "#FFFFFF"

_RULER_W = 46      # 左侧深度标尺宽度
_RULER_H = 24      # 底部 ping 标尺高度


class DepthRulerWidget(QWidget):
    """左侧深度标尺：刻度贴着声学图的数据带绘制。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("depthRuler")
        self.setFixedWidth(_RULER_W)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self._max_depth = 0.0
        self._profile = None
        self._band = (0.0, 1.0)  # 数据带在控件内的纵向比例

    def set_profile(self, profile):
        self._profile = np.asarray(profile, dtype=float)
        valid = self._profile[np.isfinite(self._profile)]
        self._max_depth = float(valid.max()) if valid.size else 0.0
        self.update()

    def set_data_band(self, top_ratio: float, bottom_ratio: float):
        # 缩放后的数据带可超出窗口，截断会令标尺错误地始终显示全深度。
        self._band = (top_ratio, bottom_ratio)
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor(_PAPER))
            if self._profile is None or not self._profile.size:
                return
            painter.setFont(QFont("Segoe UI", 8))
            h = painter.fontMetrics().height()
            top, bottom = self._band
            if bottom <= top:
                return
            # 与渲染器使用同一屏幕→样本变换，再按代表剖面插值，兼容非等距深度。
            count = max(1, self.height() // max(42, h * 2))
            for i in range(count + 1):
                ratio = i / count
                sample = (ratio - top) * self._profile.size / (bottom - top)
                idx = min(self._profile.size - 1, max(0, int(sample)))
                val = self._profile[idx]
                if idx + 1 < self._profile.size:
                    val += (sample - idx) * (self._profile[idx + 1] - val)
                if not np.isfinite(val):
                    continue
                y = min(self.height() - 1, round(ratio * self.height()))
                painter.setPen(QPen(QColor(_RULE), 1))
                painter.drawLine(self.width() - 5, y, self.width(), y)
                painter.setPen(QColor(_MUTED))
                pos = min(max(0, y - h / 2), self.height() - h)
                painter.drawText(QRectF(0, pos, self.width() - 8, h),
                                 Qt.AlignRight | Qt.AlignVCenter, f"{val:.1f}")


class PingRulerWidget(QWidget):
    """底部 ping 标尺：与声学图横向数据带对齐。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pingRuler")
        self.setFixedHeight(_RULER_H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._n_pings = 0
        self.legend_width = 0
        self._view = (0.0, 1.0)

    def set_ping_count(self, n_pings: int):
        self._n_pings = max(0, int(n_pings or 0))
        self.update()

    def set_view_ratio(self, start: float, end: float):
        self._view = (max(0.0, start), min(1.0, max(start, end)))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(_PAPER))
        if self._n_pings <= 0:
            painter.end()
            return

        painter.setFont(QFont("Segoe UI", 8))
        start, end = self._view
        span = max(1e-6, end - start)
        width = max(1, self.width() - self.legend_width)
        painter.setClipRect(0, 0, width, self.height())
        n_ticks = max(1, min(6, width // 80, int(span * self._n_pings)))
        for i in range(n_ticks + 1):
            ratio = i / n_ticks
            x = min(width - 1, round(ratio * width))
            ping = min(self._n_pings - 1, round((start + span * ratio) * self._n_pings))
            painter.setPen(QPen(QColor(_RULE), 1))
            painter.drawLine(int(x), 0, int(x), 4)
            painter.setPen(QColor(_MUTED))
            text_rect = QRectF(x - 34, 6, 68, 14)
            align = Qt.AlignHCenter | Qt.AlignVCenter
            if i == 0:
                text_rect = QRectF(x, 6, 68, 14)
                align = Qt.AlignLeft | Qt.AlignVCenter
            elif i == n_ticks:
                text_rect = QRectF(x - 68, 6, 68, 14)
                align = Qt.AlignRight | Qt.AlignVCenter
            painter.drawText(text_rect, align, f"{ping:,}")
        painter.end()


class ProbeOverlayCard(QWidget):
    """声学图右上角的探针浮卡：游标 / Sv / GPS 三行。"""

    content_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("probeCard")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        # QWidget 子类默认不画 QSS 背景，必须显式开启
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        # QWidget 子类布局不读取 QSS padding，显式留白以避开左侧 3px 青墨饰条
        layout.setSizeConstraint(QLayout.SetNoConstraint)
        layout.setContentsMargins(11, 6, 10, 6)
        layout.setSpacing(3)

        self._lbl_cursor_cap, self.lbl_cursor = self._row(layout, T("probe_cursor"))
        self._lbl_sv_cap, self.lbl_sv = self._row(layout, T("probe_sv"))
        self._lbl_gps_cap, self.lbl_gps = self._row(layout, T("probe_gps"))
        self._gps_row = layout.itemAt(layout.count() - 1).layout()
        self.clear()

    def _row(self, layout, caption) -> tuple[QLabel, QLabel]:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(caption, self)
        label.setObjectName("probeLabel")
        label.setMinimumWidth(46)
        value = QLabel("", self)
        value.setObjectName("probeValue")
        value.setProperty("mono", "true")
        row.addWidget(label)
        row.addWidget(value, 1)
        layout.addLayout(row)
        return label, value

    def fitted_size(self, available):
        # 文字刚更新时 Qt 尚未处理 LayoutRequest，主动刷新嵌套行后再取尺寸。
        margins = self.layout().contentsMargins()
        gps_width = (margins.left() + margins.right() + self._lbl_gps_cap.minimumWidth()
                     + self._gps_row.spacing() + self.lbl_gps.sizeHint().width())
        self.lbl_gps.setVisible(gps_width <= available)
        self._lbl_gps_cap.setVisible(gps_width <= available)
        self.layout().activate()
        return self.sizeHint()

    def set_sv_label(self, corrected: bool = True):
        """按当前显示的 Sv 变量切换第二行标签文案。"""
        self._lbl_sv_cap.setText(T("probe_sv") if corrected else T("display_sv_raw"))
        self.content_changed.emit()

    def set_cursor(self, ping: int, depth: float):
        self.lbl_cursor.setText(T("probe_cursor_fmt", ping=int(ping), depth=float(depth)))
        self.content_changed.emit()

    def set_sv(self, sv: float):
        self.lbl_sv.setText(T("probe_sv_fmt", sv=float(sv)))
        self.content_changed.emit()

    def set_gps(self, text: str):
        self.lbl_gps.setText(text or "--")
        self.content_changed.emit()

    def update_probe(self, ping: int, depth: float, sv: float | None = None, gps_text: str | None = None):
        """兼容批量更新入口。"""
        self.lbl_cursor.setText(T("probe_cursor_fmt", ping=int(ping), depth=float(depth)))
        if sv is not None:
            self.lbl_sv.setText(T("probe_sv_fmt", sv=float(sv)))
        if gps_text is not None:
            self.lbl_gps.setText(gps_text or "--")
        self.content_changed.emit()

    def clear(self):
        """无数据时只留占位提示，卡片仍占位以免布局跳动。"""
        self.lbl_cursor.setText(T("probe_empty"))
        self.lbl_sv.setText("--")
        self.lbl_gps.setText("--")
        self.content_changed.emit()

    def clear_probe(self):
        """兼容清空入口。"""
        self.clear()

    def retranslate_ui(self):
        self._lbl_cursor_cap.setText(T("probe_cursor"))
        self._lbl_sv_cap.setText(T("probe_sv"))
        self._lbl_gps_cap.setText(T("probe_gps"))
        self.clear()


class EchogramPlotCard(QWidget):
    """声学图卡片：标题 + 左侧深度标尺 + 图 + 底部 ping 标尺 + 探针浮卡。"""

    def __init__(self, echogram: QWidget, parent=None):
        super().__init__(parent)
        self.setObjectName("plotCard")
        self._echogram = echogram
        echogram.set_show_overlay_text(False)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)

        # ── 标题栏 ──
        header = QWidget(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 6, 12, 6)
        self.lbl_title = QLabel(T("plot_title_default"), header)
        self.lbl_title.setObjectName("plotTitle")
        self.lbl_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        header_layout.addWidget(self.lbl_title, 1)
        outer.addWidget(header)

        # ── 图区：深度标尺 + 声学图 ──
        body = QWidget(self)
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        self.depth_ruler = DepthRulerWidget(body)
        grid.addWidget(self.depth_ruler, 0, 0)
        # 声学图外再套一层细轴框，帧线与两条标尺齐平
        self.echogram_frame = QFrame(body)
        self.echogram_frame.setObjectName("echogramFrame")
        frame_layout = QVBoxLayout(self.echogram_frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)
        frame_layout.addWidget(self._echogram)
        grid.addWidget(self.echogram_frame, 0, 1)
        # 底部标尺左侧留出深度标尺宽度，保证 ping 刻度与图像对齐
        self.ping_ruler = PingRulerWidget(body)
        grid.addWidget(self.ping_ruler, 1, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(0, 1)
        outer.addWidget(body, 1)

        self.probe = ProbeOverlayCard(self._echogram)
        self.probe.content_changed.connect(self._place_probe)
        echogram.zoom_changed.connect(self.sync_from_renderer)
        echogram.data_changed.connect(self._reset_profile)
        self.sync_from_renderer()

    # ── 数据同步 ────────────────────────────────────────────

    def set_title_channel(self, channel: str | None):
        if channel:
            self.lbl_title.setText(T("plot_title_fmt", channel=channel))
        else:
            self.lbl_title.setText(T("plot_title_default"))

    def _reset_profile(self):
        self.depth_ruler.set_profile(np.arange(self._echogram._n_samples))
        self.probe.clear()

    def set_depth_coordinates(self, ds):
        # v2.0.1 的代表剖面使用有效样本最多的 ping，并补齐缺失列。
        self.depth_ruler.set_profile(get_vertical_coords(ds))

    def set_depth_range(self, max_depth: float):
        self.depth_ruler.set_profile(np.linspace(0, max_depth, self._echogram._n_samples))

    def sync_from_renderer(self):
        renderer = self._echogram
        height = max(1, renderer._plot_rect().height())
        top = renderer._offset_y / height
        self.depth_ruler.set_data_band(top, top + renderer._zoom_y * renderer._n_samples / height)
        self.ping_ruler.legend_width = renderer.legend.width()
        self.ping_ruler.set_ping_count(renderer.get_ping_count())
        self.ping_ruler.set_view_ratio(*renderer.get_view_ratio())
        self._place_probe()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.sync_from_renderer()

    def _place_probe(self):
        rect = self._echogram._plot_rect()
        available = max(0, rect.width() - 24)
        # 紧凑模式先省略 GPS，完整值仍在状态栏。极窄时收起浮卡并清空占位。
        size = self.probe.fitted_size(available)
        if size.width() > available or size.height() + 30 > rect.height():
            self.probe.hide()
            self.probe.setGeometry(0, 0, 0, 0)
            return
        right = self._echogram.width() - self._echogram.legend.width() - 12
        self.probe.setGeometry(right - size.width(), 30, size.width(), size.height())
        self.probe.show()
        self.probe.raise_()

    def retranslate_ui(self):
        self.lbl_title.setText(T("plot_title_default"))
        self.probe.retranslate_ui()
