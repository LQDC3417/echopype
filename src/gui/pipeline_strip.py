"""流水线步骤条：五步状态胶囊 + Sv 变量切换 + 分析区域提示。"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolButton, QWidget,
)

from src.gui.i18n import T

# 步骤定义：(键, 图标名占位, 默认细节文本键)
STEP_KEYS = ("step_sv", "step_noise", "step_bottom", "step_schools", "step_integration")


class PipelineStripWidget(QWidget):
    """顶部浅灰步骤条。节点状态用动态属性 state 驱动配色。"""

    step_clicked = Signal(str)          # 传出步骤键，供主窗定位到对应参数分组
    variable_switched = Signal(str)     # "Sv_corrected" 或 "Sv"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pipelineStrip")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(4)

        self._nodes: dict[str, QLabel] = {}
        self._details: dict[str, str] = {}
        self._states: dict[str, str] = {}
        self._compact = False  # 窄窗口下省略细节文本，避免节点被压扁
        self._analysis_surface_m: float | None = None
        for index, key in enumerate(STEP_KEYS):
            if index:
                arrow = QLabel("→", self)
                arrow.setObjectName("stepArrow")
                row.addWidget(arrow)
            node = QLabel(T(key), self)
            node.setObjectName("stepNode")
            node.setProperty("state", "idle")
            node.setCursor(Qt.PointingHandCursor)
            node.mousePressEvent = lambda event, k=key: self._on_node_clicked(event, k)
            row.addWidget(node)
            self._nodes[key] = node

        row.addSpacing(10)
        # Sv 变量切换：原始 / 去噪，放进凹槽避免默认按钮感
        var_box = QFrame(self)
        var_box.setObjectName("varSegmented")
        var_row = QHBoxLayout(var_box)
        var_row.setContentsMargins(2, 1, 2, 1)
        var_row.setSpacing(1)
        self._var_group = QButtonGroup(self)
        self._var_group.setExclusive(True)
        self.btn_sv_raw = self._var_button(T("display_sv_raw"), checked=True)
        self.btn_sv_clean = self._var_button(T("display_sv_corrected"), checked=False)
        self.btn_sv_clean.setEnabled(False)  # 未去噪前禁用去噪视图切换
        var_row.addWidget(self.btn_sv_raw)
        var_row.addWidget(self.btn_sv_clean)
        row.addWidget(var_box)
        self.btn_sv_clean.toggled.connect(self._on_clean_toggled)

        spacer = QWidget(self)
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row.addWidget(spacer)

        self.lbl_meta = QLabel("", self)
        self.lbl_meta.setObjectName("pipelineMeta")
        self.lbl_meta.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.lbl_meta, 1)

    def _var_button(self, text, checked):
        button = QToolButton(self)
        button.setText(text)
        button.setCheckable(True)
        button.setChecked(checked)
        button.setCursor(Qt.PointingHandCursor)
        self._var_group.addButton(button)
        return button

    def _on_clean_toggled(self, checked: bool):
        self.variable_switched.emit("Sv_corrected" if checked else "Sv")

    def _on_node_clicked(self, event, key):
        if event.button() == Qt.LeftButton:
            self.step_clicked.emit(key)

    def set_step(self, key: str, state: str, detail: str | None = None):
        """更新单步状态：state 取 done / active / idle。detail 为 None 时保留已有摘要。"""
        norm_key = key if key in self._nodes else f"step_{key}"
        if norm_key not in self._nodes:
            return
        if detail is not None:
            self._details[norm_key] = detail
        self._states[norm_key] = state
        self._render_node(norm_key)

    def _render_node(self, key: str):
        """按当前宽度决定是否附带细节文本。"""
        node = self._nodes[key]
        state = self._states.get(key, "idle")
        detail = self._details.get(key, "")
        text = T(key)
        if not self._compact:
            if state == "done" and detail:
                text = T("step_done_fmt", name=T(key), detail=detail)
            elif state == "active":
                text = T("step_done_fmt", name=T(key), detail=detail or T("step_running"))
        if state == "done":
            # 完成态以勾号标记，青绿由 QSS 的 done 配色给出
            text = "✓ " + text
        node.setText(text)
        node.setProperty("state", state)
        # 动态属性变化后必须重新走一遍样式解析
        node.style().unpolish(node)
        node.style().polish(node)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # 1400/1440px 窗口扣掉右侧 332px 检查器后仍 >=960px，可完整展示细节；1100px 窄窗降级为紧凑步骤名
        compact = self.width() < 960
        if compact != self._compact:
            self._compact = compact
            for key in self._nodes:
                self._render_node(key)

    def reset_steps(self):
        for key in STEP_KEYS:
            self.set_step(key, "idle", T("step_pending"))

    def set_analysis_region(self, surface_m: float | None):
        """右侧提示分析区域的表线深度；None 表示未限定。"""
        self._analysis_surface_m = surface_m
        if surface_m is None:
            self.lbl_meta.setText("")
            self.lbl_meta.setToolTip("")
            return
        self.lbl_meta.setText(T("step_analysis_region_fmt", surface=surface_m))
        self.lbl_meta.setToolTip(self.lbl_meta.text())

    def set_clean_enabled(self, enabled: bool):
        """仅当存在 Sv_corrected 数据时启用去噪视图切换。"""
        self.btn_sv_clean.setEnabled(bool(enabled))
        if not enabled:
            self.set_sv_variable(False)

    def set_sv_variable(self, corrected: bool):
        """外部同步变量切换按钮，不重复触发信号。"""
        if corrected:
            self.btn_sv_clean.setEnabled(True)
        self.btn_sv_raw.blockSignals(True)
        self.btn_sv_clean.blockSignals(True)
        if corrected:
            self.btn_sv_clean.setChecked(True)
        else:
            self.btn_sv_raw.setChecked(True)
        self.btn_sv_raw.blockSignals(False)
        self.btn_sv_clean.blockSignals(False)

    def retranslate_ui(self):
        for key, node in self._nodes.items():
            self.set_step(key, node.property("state") or "idle", self._details.get(key, ""))
        self.btn_sv_raw.setText(T("display_sv_raw"))
        self.btn_sv_clean.setText(T("display_sv_corrected"))
        self.set_analysis_region(self._analysis_surface_m)
