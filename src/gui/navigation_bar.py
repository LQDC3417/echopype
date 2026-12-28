"""Echogram 底部导航滑块 — 缩略图 + 可拖动视口矩形。

功能（参照 Echoview）：
- 绘制全部数据缩略图（低分辨率）
- 当前可见范围用半透明矩形高亮
- 拖动矩形 → 更新主视图 offset_x（水平导航）
"""

import numpy as np
from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QLabel, QWidget

from src.gui.i18n import T

# 昼光实验室配色
_BAR_BG = "#FFFFFF"
_BAR_RULE = "#E2E8F0"
_VIEW_PEN = "#0E7480"
_VIEW_FILL = QColor(14, 116, 128, 34)
_SHADE = QColor(255, 255, 255, 165)


class EchogramNavBar(QWidget):
    """底部缩略图导航滑块"""

    view_moved = Signal(float, float)  # (start_ratio, end_ratio)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("echogramNavBar")
        self.setFixedHeight(40)
        self._thumb: np.ndarray | None = None
        self._thumb_qimage: QImage | None = None
        self._view_ratio = (0.0, 1.0)  # 当前可见范围
        self._dragging = False
        self._total_pings = 0

        # 左右两端的信息标签，缩略图绘制在两者之间
        self.lbl_total = QLabel("", self)
        self.lbl_total.setObjectName("navTotal")
        self.lbl_total.setProperty("muted", "true")
        self.lbl_total.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.lbl_range = QLabel("", self)
        self.lbl_range.setObjectName("navRange")
        self.lbl_range.setProperty("mono", "true")
        self.lbl_range.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._update_range_label()

    # ── 数据 ────────────────────────────────────────────────

    def set_thumbnail(self, sv: np.ndarray | None) -> None:
        """输入 Sv 形状为 (ping, sample)，缩略图宽轴为 ping。"""
        self.set_total_pings(0 if sv is None else len(sv))
        if sv is None or not sv.size or 0 in sv.shape:
            self._thumb = None
            self._thumb_qimage = None
            self._view_ratio = (0.0, 1.0)
            self._update_range_label()
            self.update()
            return
        image = sv.T
        step_h = max(1, (image.shape[0] + 35) // 36)
        step_w = max(1, (image.shape[1] + 799) // 800)
        image = image[::step_h, ::step_w]
        valid = np.isfinite(image)
        thumb = np.full(image.shape, 255, dtype=np.uint8)
        if valid.any():
            low, high = np.percentile(image[valid], [2, 98])
            if high <= low:
                low, high = image[valid].min(), image[valid].max()
            if high > low:
                # 白纸底：强回波画深色，弱回波接近纸白
                norm = np.clip((image[valid] - low) * (255 / (high - low)), 0, 255)
                thumb[valid] = (255 - norm).astype(np.uint8)
        self._thumb = np.ascontiguousarray(thumb, dtype=np.uint8)
        self._thumb_qimage = QImage(
            self._thumb.data, self._thumb.shape[1], self._thumb.shape[0],
            self._thumb.strides[0], QImage.Format_Grayscale8,
        ).copy()
        self.update()

    def set_total_pings(self, pings: int) -> None:
        """左下角显示全航程 ping 数。"""
        self._total_pings = int(pings or 0)
        if self._total_pings > 0:
            self.lbl_total.setText(T("nav_all_pings_fmt", pings=self._total_pings))
        else:
            self.lbl_total.setText("")
        self._layout_labels()

    def set_view_ratio(self, start: float, end: float) -> None:
        """更新当前可见范围（0-1）。"""
        self._view_ratio = (start, end)
        self._update_range_label()
        self.update()

    def _update_range_label(self):
        start, end = self._view_ratio
        self.lbl_range.setText(f"{start * 100:.0f}% – {end * 100:.0f}%")

    # ── 布局与绘制 ──────────────────────────────────────────

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_labels()

    def _layout_labels(self):
        """标签贴左右内边距，缩略图占用中间区域。"""
        h = self.height()
        left_w = self.lbl_total.sizeHint().width() + 8
        right_w = self.lbl_range.sizeHint().width() + 8
        self.lbl_total.setGeometry(10, 0, max(left_w, 0), h)
        self.lbl_range.setGeometry(max(10, self.width() - right_w - 10), 0, right_w, h)

    def _image_rect(self) -> QRectF:
        left = self.lbl_total.sizeHint().width() + 26
        right = self.width() - self.lbl_range.sizeHint().width() - 26
        return QRectF(left, 6, max(1.0, right - left), self.height() - 12)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        painter.fillRect(self.rect(), QColor(_BAR_BG))
        painter.fillRect(0, 0, w, 1, QColor(_BAR_RULE))
        if self._thumb_qimage is None or w <= 0:
            painter.end()
            return
        rect = self._image_rect()
        painter.setPen(QPen(QColor(_BAR_RULE), 1))
        painter.drawRect(rect)
        painter.drawImage(rect.adjusted(1, 1, -1, -1), self._thumb_qimage)

        start, end = self._view_ratio
        x0 = rect.left() + max(0.0, min(1.0, start)) * rect.width()
        x1 = rect.left() + max(0.0, min(1.0, end)) * rect.width()
        x1 = max(x0, x1)
        painter.fillRect(QRectF(rect.left(), rect.top(), x0 - rect.left(), rect.height()), _SHADE)
        painter.fillRect(QRectF(x1, rect.top(), rect.right() - x1, rect.height()), _SHADE)
        painter.setPen(QPen(QColor(_VIEW_PEN), 1.5))
        painter.setBrush(_VIEW_FILL)
        painter.drawRect(QRectF(x0 + 0.75, rect.top() + 0.75,
                                max(0.0, x1 - x0 - 1.5), rect.height() - 1.5))
        painter.end()

    # ── 交互 ────────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:
        if self._thumb_qimage is None:
            return
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self._move_to(event.position().x())

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self._move_to(event.position().x())

    def mouseReleaseEvent(self, event) -> None:
        self._dragging = False

    def _move_to(self, x: float) -> None:
        """将视口中心移动到 x 位置。"""
        rect = self._image_rect()
        if rect.width() <= 0:
            return
        start, end = self._view_ratio
        view_w = end - start
        center = (x - rect.left()) / rect.width()
        center = max(view_w / 2, min(1 - view_w / 2, center))
        new_start = center - view_w / 2
        new_end = center + view_w / 2
        self._view_ratio = (new_start, new_end)
        self._update_range_label()
        self.view_moved.emit(new_start, new_end)
        self.update()
