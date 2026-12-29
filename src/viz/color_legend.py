"""Echogram 独立色标栏，不接受声图缩放和选区操作。"""

from matplotlib import colormaps
from PySide6.QtCore import QEvent, QRect, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QMenu, QWidget

from src.gui.i18n import T, language_events
from src.gui.theme import CHROME_COLORS


class ColorLegend(QWidget):
    HEADER = "Sv (dB)"
    BAR_RIGHT = 28
    LABEL_X = BAR_RIGHT + 11

    def __init__(self, renderer, unit_label=HEADER):
        super().__init__(renderer)
        self.renderer = renderer
        self.unit_label = unit_label
        self._prefix = "sed_legend" if unit_label == "TS (dB)" else "legend"
        language_events.changed.connect(self.refresh_layout)
        self.setAccessibleName(T(self._prefix + "_title"))
        self.setToolTip(T(self._prefix + "_hint"))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.LanguageChange, QEvent.StyleChange):
            self.refresh_layout()

    def refresh_layout(self):
        if not hasattr(self.renderer, "legend"):
            return
        self.setAccessibleName(T(self._prefix + "_title"))
        self.setToolTip(T(self._prefix + "_hint"))
        self.renderer._layout_legend()
        self.renderer._resize_view()
        self.renderer.update()
        self.update()

    def _ticks(self, height):
        # 上下各留整行标题/无数据提示，再留半行给端点刻度。
        h = self.fontMetrics().height()
        top = 16 + h + (h + 1) // 2
        bottom = height - top
        span = bottom - top
        if span < h + 10:
            return []
        count = min(11, span // (h + 10) + 1)
        high, low = self.renderer._vmax, self.renderer._vmin
        precision = 0
        values = [high + (low - high) * i / (count - 1) for i in range(count)]
        while precision < 5 and (
            len({round(v, precision) for v in values}) < count
            or round(high, precision) != high or round(low, precision) != low
        ):
            precision += 1
        return [(top + round(span * i / (count - 1)), f"{v:.{precision}f}")
                for i, v in enumerate(values)]

    def preferred_width(self, height=None):
        metrics = self.fontMetrics()
        ticks = self._ticks(self.height() if height is None else height)
        labels = [label for _, label in ticks] or [f"{self.renderer._vmin:g}", f"{self.renderer._vmax:g}"]
        return 12 + max(10 + metrics.horizontalAdvance(self.unit_label),
                        28 + metrics.horizontalAdvance(T("legend_no_data")),
                        self.LABEL_X + max(map(metrics.horizontalAdvance, labels)))

    def _text_layout(self):
        h = self.fontMetrics().height()
        header = QRect(10, 8, self.width() - 18, h)
        footer = QRect(28, self.height() - h - 8, self.width() - 36, h)
        ticks = [(QRect(self.LABEL_X, y - h // 2, self.width() - self.LABEL_X - 8, h), label)
                 for y, label in self._ticks(self.height())]
        return header, footer, ticks

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor(CHROME_COLORS["panel"]))
            painter.setPen(QColor(CHROME_COLORS["border"]))
            painter.drawLine(0, 0, 0, self.height())
            if self.renderer.get_data() is None:
                return
            header, footer, ticks = self._text_layout()
            align = Qt.AlignLeft | Qt.AlignVCenter
            painter.setPen(QColor(CHROME_COLORS["text"]))
            painter.drawText(header, align, self.unit_label)
            if not ticks:
                return
            top, bottom = ticks[0][0].center().y(), ticks[-1][0].center().y()
            gradient = QLinearGradient(0, top, 0, bottom)
            cmap = colormaps[self.renderer._cmap_name]
            for i in range(256):
                gradient.setColorAt(i / 255, QColor.fromRgbF(*cmap(1 - i / 255)))
            painter.fillRect(10, top, self.BAR_RIGHT - 10, bottom - top + 1, gradient)
            for rect, label in ticks:
                y = rect.center().y()
                painter.drawLine(self.BAR_RIGHT, y, self.BAR_RIGHT + 4, y)
                painter.drawText(rect, align, label)
            painter.fillRect(10, footer.center().y() - 6, 12, 12, QColor("#707780"))
            painter.drawText(footer, align, T("legend_no_data"))

    def wheelEvent(self, event):
        event.accept()

    def mousePressEvent(self, event):
        event.accept()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction(T("panel_display_settings"), self.renderer.display_settings_requested.emit)
        menu.exec(event.globalPos())
