"""框选目标的线性域 TS 统计与轻量直方图。"""

import numpy as np
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.core.utils import linear_mean_sv_db
from src.gui.i18n import T
from src.gui.theme import CHROME_COLORS as COLORS


def _finite(frame, column):
    if column not in frame:
        return np.empty(0)
    values = frame[column].to_numpy(dtype=float, na_value=np.nan)
    return values[np.isfinite(values)]


class Histogram(QWidget):
    def __init__(self, values, title, color):
        super().__init__()
        self.title = title
        self.color = QColor(color)
        bins = min(12, max(1, int(np.ceil(np.sqrt(values.size)))))
        self.counts, self.edges = np.histogram(values, bins=bins)
        self.setMinimumSize(290, 215)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.TextAntialiasing)
            painter.fillRect(self.rect(), QColor(COLORS["panel"]))
            painter.setPen(QColor(COLORS["text"]))
            painter.drawText(self.rect().adjusted(14, 10, -14, 0), Qt.AlignTop, self.title)
            peak = int(self.counts.max())
            if not peak:
                painter.drawText(self.rect(), Qt.AlignCenter, T("legend_no_data"))
                return
            painter.setPen(QColor(COLORS["secondary"]))
            painter.drawText(
                self.rect().adjusted(0, 10, -14, 0), Qt.AlignRight | Qt.AlignTop, T("sed_frequency")
            )
            fm = painter.fontMetrics()
            left = max(35, fm.horizontalAdvance(str(peak)) + 16)
            bottom = self.height() - fm.height() - 16
            height = bottom - 45
            right = self.width() - 30
            for tick in sorted({0, peak // 2, peak}):
                y = bottom - round(tick / peak * height)
                painter.setPen(QColor(COLORS["border"]))
                painter.drawLine(left, y, right, y)
                painter.setPen(QColor(COLORS["secondary"]))
                painter.drawText(
                    QRect(0, y - 12, left - 7, 24), Qt.AlignVCenter | Qt.AlignRight, str(tick)
                )
            step = (right - left) / len(self.counts)
            for i, count in enumerate(self.counts):
                h = round(int(count) / peak * height)
                if count:
                    h = max(1, h)
                    painter.fillRect(
                        left + round(i * step) + 1,
                        bottom - h,
                        max(1, round(step) - 2),
                        h,
                        self.color,
                    )
            for i in sorted({0, len(self.counts) // 2, len(self.counts)}):
                label = f"{self.edges[i]:.2f}"
                width = fm.horizontalAdvance(label) + 4
                x = min(self.width() - width, left + round(i * step) - width // 2)
                painter.drawText(QRect(x, bottom + 5, width, fm.height()), Qt.AlignCenter, label)


class SedStatsDialog(QDialog):
    def __init__(self, targets, summary, parent=None):
        super().__init__(parent)
        self.setWindowTitle(T("sed_stats"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(16)
        lo, hi = summary["depth_min"], summary["depth_max"]
        depth = f"{lo:.2f}–{hi:.2f} m" if np.isfinite([lo, hi]).all() else "—"
        ping = f"{summary['ping_start']:,}–{summary['ping_end']:,}"
        heading = QLabel(
            f"{T('sed_count', n=len(targets))}    ·    {T('probe_ping')} {ping}"
            f"    ·    {T('probe_depth')} {depth}"
        )
        heading.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {COLORS['text']}")
        layout.addWidget(heading)
        ts = _finite(targets, "ts_db")
        # 先将 TS 转为线性量求算术平均，再转回 dB。
        self.stats = {
            "sed_mean": linear_mean_sv_db(ts),
            "sed_median": float(np.median(ts)) if ts.size else np.nan,
            "sed_min": float(ts.min()) if ts.size else np.nan,
            "sed_max": float(ts.max()) if ts.size else np.nan,
        }
        if targets.empty:
            layout.addWidget(QLabel(T("sed_empty")))
        else:
            grid = QGridLayout()
            for i, (key, value) in enumerate(self.stats.items()):
                caption = QLabel(T(key))
                caption.setStyleSheet(f"color: {COLORS['secondary']}")
                grid.addWidget(caption, 0, i)
                number = QLabel(f"{value:.3f} dB" if np.isfinite(value) else "—")
                number.setStyleSheet(
                    f"font-size: 17px; font-weight: 600; color: {COLORS['accent']}"
                )
                grid.addWidget(number, 1, i)
                grid.setColumnStretch(i, 1)
            layout.addLayout(grid)
            charts = QHBoxLayout()
            self.depth_hist = Histogram(_finite(targets, "depth_m"), T("sed_depth_hist"), "#208873")
            self.ts_hist = Histogram(ts, T("sed_ts_hist"), COLORS["accent"])
            charts.addWidget(self.depth_hist)
            charts.addWidget(self.ts_hist)
            layout.addLayout(charts, 1)
            self.resize(690, 426)
        close = QPushButton(T("sed_stats_close"))
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)
