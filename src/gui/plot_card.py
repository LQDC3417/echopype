"""绘图卡片：标题栏 + 深度标尺 + 声学图 + ping 标尺 + 探针浮卡。

标尺只读渲染器的视图参数（offset/zoom/样本数），不改动渲染逻辑。
"""

import numpy as np
from PySide6.QtCore import QRect, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QSizePolicy,
    QToolButton, QVBoxLayout, QWidget,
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
        self.scrollbar_width = 0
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
        width = max(1, self.width() - self.legend_width - self.scrollbar_width)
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


class ProbeCard(QWidget):
    """鼠标穿透的读数浮卡，狭窄时由状态栏承担读数。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("probeCard")
        font = self.font()
        font.setPixelSize(10)  # 独立嵌入画布时也保持紧凑；工作台字号由主题统一设置
        self.setFont(font)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_StyledBackground)
        self.hide()
        layout = QGridLayout(self)
        layout.setSizeConstraint(QLayout.SetNoConstraint)
        layout.setContentsMargins(11, 6, 10, 6)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(3)

    def _row(self, layout, row):
        label = QLabel(self)
        label.setObjectName("probeLabel")
        value = QLabel("--", self)
        value.setObjectName("probeValue")
        value.setProperty("mono", "true")
        layout.addWidget(label, row, 0)
        layout.addWidget(value, row, 1)
        return label, value

    def place(self, pos):
        if pos is None:
            self.hide()
            return
        bounds = self.parentWidget()._plot_rect().adjusted(12, 12, -12, -12)
        # GPS 和深度可能在本次移动中改变列宽，先刷新布局再判断翻转方向。
        self.layout().activate()
        size = self.sizeHint()
        if size.width() > bounds.width() or size.height() > bounds.height():
            self.hide()
            self.setGeometry(QRect())
            return

        def position(cursor, length, low, high):
            start = cursor + 14
            if start + length - 1 > high:
                start = cursor - length - 14
            return max(low, min(start, high - length + 1))

        x = position(pos.x(), size.width(), bounds.left(), bounds.right())
        y = position(pos.y(), size.height(), bounds.top(), bounds.bottom())
        rect = QRect(x, y, size.width(), size.height())
        if rect.contains(pos):
            self.hide()
            return
        self.setGeometry(rect)
        self.show()
        self.raise_()


class ProbeOverlayCard(ProbeCard):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = self.layout()
        self._corrected = False
        self._lbl_ping_cap, self.lbl_ping = self._row(layout, 0)
        self._lbl_depth_cap, self.lbl_depth = self._row(layout, 1)
        self._lbl_sv_cap, self.lbl_sv = self._row(layout, 2)
        self._lbl_gps_cap, self.lbl_gps = self._row(layout, 3)
        self.retranslate_ui()

    def set_sv_label(self, corrected: bool):
        self._corrected = corrected
        self._lbl_sv_cap.setText(T("display_sv_corrected" if corrected else "display_sv_raw"))

    def set_sv(self, sv: float):
        self.lbl_sv.setText(T("probe_sv_fmt", sv=sv) if np.isfinite(sv) else "--")

    def update_probe(self, ping: int, depth: float, sv: float | None = None, gps_text: str | None = None):
        self.lbl_ping.setText(f"#{ping:,}")
        self.lbl_depth.setText(f"{depth:.2f} m" if np.isfinite(depth) else "--")
        if sv is not None:
            self.set_sv(sv)
        if gps_text is not None:
            self.lbl_gps.setText(gps_text or "--")

    def clear(self):
        self.hide()
        for label in (self.lbl_ping, self.lbl_depth, self.lbl_sv, self.lbl_gps):
            label.setText("--")

    def retranslate_ui(self):
        self._lbl_ping_cap.setText(T("probe_ping"))
        self._lbl_depth_cap.setText(T("probe_depth"))
        self.set_sv_label(self._corrected)
        self._lbl_gps_cap.setText(T("probe_gps"))


class BasePlotCard(QWidget):
    """共用图框和标尺，确保两种声图使用相同的边距。"""

    def _add_canvas(self, outer):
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

        self._echogram.zoom_changed.connect(self.sync_from_renderer)
        self.sync_from_renderer()

    def sync_from_renderer(self):
        renderer = self._echogram
        height = max(1, renderer._plot_rect().height())
        top = renderer._offset_y / height
        self.depth_ruler.set_data_band(top, top + renderer._zoom_y * renderer._n_samples / height)
        self.ping_ruler.legend_width = renderer.legend.width()
        bar = renderer.vertical_scrollbar
        self.ping_ruler.scrollbar_width = 0 if bar.isHidden() else bar.width()
        self.ping_ruler.set_ping_count(renderer.get_ping_count())
        self.ping_ruler.set_view_ratio(*renderer.get_view_ratio())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.sync_from_renderer()


class EchogramPlotCard(BasePlotCard):
    """声学图卡片：标题 + 左侧深度标尺 + 图 + 底部 ping 标尺 + 探针浮卡。"""

    variable_switched = Signal(str)

    def __init__(self, echogram: QWidget, parent=None, *, probe_reader=None):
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
        self._analysis_surface_m = None
        self.region_badge = QLabel(header)
        self.region_badge.setObjectName("analysisRegionBadge")
        self.region_badge.hide()
        header_layout.addWidget(self.region_badge)

        segment = QFrame(header)
        segment.setObjectName("varSegmented")
        row = QHBoxLayout(segment)
        row.setContentsMargins(2, 1, 2, 1)
        row.setSpacing(1)
        self._var_group = QButtonGroup(segment)
        self.btn_sv_raw = QToolButton(segment)
        self.btn_sv_clean = QToolButton(segment)
        for button, key in ((self.btn_sv_raw, "display_sv_raw"),
                            (self.btn_sv_clean, "display_sv_corrected")):
            button.setText(T(key))
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            self._var_group.addButton(button)
            row.addWidget(button)
        self.btn_sv_raw.setChecked(True)
        self.btn_sv_clean.setEnabled(False)
        self.btn_sv_clean.toggled.connect(
            lambda checked: self.variable_switched.emit("Sv_corrected" if checked else "Sv")
        )
        header_layout.addWidget(segment)
        outer.addWidget(header)

        self._add_canvas(outer)
        self.probe = ProbeOverlayCard(self._echogram)
        # 主窗口提供逐 ping 的物理深度和 GPS；独立画布回退到标尺剖面。
        echogram.mouse_moved.connect(probe_reader or self._read_profile)
        echogram.sv_at_cursor.connect(lambda x, y, sv: self.probe.set_sv(sv))
        echogram.hover_changed.connect(self.probe.place)
        echogram.data_changed.connect(self._reset_profile)

    # ── 数据同步 ────────────────────────────────────────────

    def set_analysis_region(self, surface_m: float | None):
        self._analysis_surface_m = surface_m
        text = T("step_analysis_region_fmt", surface=surface_m) if surface_m is not None else ""
        self.region_badge.setText(text)
        self.region_badge.setToolTip(text)
        self.region_badge.setVisible(surface_m is not None)

    def set_clean_enabled(self, enabled: bool):
        self.btn_sv_clean.setEnabled(enabled)
        if not enabled:
            self.set_sv_variable(False)

    def set_sv_variable(self, corrected: bool):
        with QSignalBlocker(self.btn_sv_clean), QSignalBlocker(self.btn_sv_raw):
            (self.btn_sv_clean if corrected else self.btn_sv_raw).setChecked(True)
        self.probe.set_sv_label(corrected)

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

    def _read_profile(self, ping, sample):
        profile = self.depth_ruler._profile
        idx = round(sample)
        depth = profile[idx] if profile is not None and 0 <= idx < len(profile) else np.nan
        self.probe.update_probe(round(ping), depth)

    def retranslate_ui(self):
        self.lbl_title.setText(T("plot_title_default"))
        self.btn_sv_raw.setText(T("display_sv_raw"))
        self.btn_sv_clean.setText(T("display_sv_corrected"))
        self.set_analysis_region(self._analysis_surface_m)
        self.probe.retranslate_ui()


class SedEchogramPlotCard(BasePlotCard):
    """单体目标声图，与 Sv 共用标尺样式，独立调整 TS 范围。"""

    close_requested = Signal()

    def __init__(self, echogram, parent=None):
        super().__init__(parent)
        self.setObjectName("plotCard")
        self._echogram = echogram
        self.probe = echogram.probe
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(12, 6, 12, 6)
        header.setSpacing(8)
        title = QLabel(T("sed_title"))
        title.setObjectName("plotTitle")
        header.addWidget(title)
        self.count_badge = QLabel(T("sed_count", n=0))
        self.count_badge.setObjectName("analysisRegionBadge")
        header.addWidget(self.count_badge)
        header.addStretch()
        controls = QFrame()
        controls.setObjectName("varSegmented")
        row = QHBoxLayout(controls)
        row.setContentsMargins(2, 1, 2, 1)
        row.setSpacing(1)
        self.box_button = QToolButton()
        self.box_button.setText(T("sed_box"))
        self.box_button.setToolTip(T("sed_box_hint"))
        self.box_button.setCheckable(True)
        self.box_button.toggled.connect(echogram.set_box_mode)
        row.addWidget(self.box_button)
        self.scale_button = QToolButton()
        self.scale_button.setText(T("sed_legend_title"))
        self.scale_button.clicked.connect(self._show_scale)
        row.addWidget(self.scale_button)
        self.close_button = QToolButton()
        self.close_button.setText("×")
        self.close_button.setToolTip(T("sed_close"))
        self.close_button.setAccessibleName(T("sed_close"))
        self.close_button.clicked.connect(self.close_requested)
        row.addWidget(self.close_button)
        header.addWidget(controls)
        outer.addLayout(header)
        self._add_canvas(outer)
        echogram.display_settings_requested.connect(self._show_scale)
        echogram.count_changed.connect(self._set_count)
        echogram.targets_selected.connect(self._show_box_stats)

    def _show_box_stats(self, targets, summary):
        from src.gui.sed_stats_dialog import SedStatsDialog

        dialog = SedStatsDialog(targets, summary, self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        self._echogram.count_changed.connect(dialog.reject)
        dialog.open()

    def _set_count(self, count):
        self.count_badge.setText(T("sed_count", n=count))

    def _show_scale(self):
        from src.gui.display_settings_dialog import DisplaySettingsDialog

        r = self._echogram
        dialog = DisplaySettingsDialog(r._cmap_name, r._vmin, r._vmax, self, unit="TS")
        dialog.settings_applied.connect(r.set_colormap)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.show()
