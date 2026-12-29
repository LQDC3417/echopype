"""右侧属性面板：文件信息 + 处理参数 + 统计结果

设计原则：
- 中文为默认语言，可切换英文
- 参数分组清晰，一屏可见
- 数值输入紧凑，标签左对齐
- 结果区域突出显示
- 网格配置增强：统计指标选择、输出格式、输入验证
- 支持预设配置加载
- 参照 Echoview 右侧 Properties 面板
"""

from pathlib import Path

import yaml
from PySide6.QtCore import QSettings, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.gui.icons import icon
from src.gui.collapsible_section import CollapsibleSection
from src.gui.i18n import T
from src.viz.echogram_viewport import (
    DEFAULT_BOTTOM_WIDTH, DEFAULT_GRID_ALPHA, DEFAULT_SURFACE_WIDTH,
    LINE_WIDTH_RANGE, MAX_GRID_ALPHA,
)

# 预设配置文件路径
PRESETS_FILE = Path(__file__).parent / "assets" / "presets.yaml"


class _InfoRow(QWidget):
    """信息行：标签 + 值（紧凑布局）"""
    def __init__(self, label: str, value: str = "--"):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.lbl_label = QLabel(label)
        self.lbl_label.setStyleSheet("color: #5C6773; font-size: 11px;")
        self.lbl_label.setFixedWidth(70)

        self.lbl_value = QLabel(value)
        self.lbl_value.setStyleSheet("color: #1F2933; font-size: 11px;")
        self.lbl_value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_value.setWordWrap(True)
        self.lbl_value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.setAlignment(self.lbl_label, Qt.AlignTop)

        layout.addWidget(self.lbl_label)
        layout.addWidget(self.lbl_value, 1)

    def set_value(self, value: str):
        """设置值并更新样式"""
        self.lbl_value.setText(value)
        self.lbl_value.setToolTip(value)
        no_data_values = ["--", T("info_no_data"), ""]
        if value in no_data_values:
            self.lbl_value.setStyleSheet("color: #9AA3AD; font-size: 11px;")
        else:
            self.lbl_value.setStyleSheet("color: #1F2933; font-size: 11px;")


class FileInfoTab(QWidget):
    """文件信息标签页"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setSpacing(4)
        layout.setContentsMargins(8, 8, 8, 8)

        self.row_sonar = _InfoRow(T("info_sonar_model"))
        self.row_freq = _InfoRow(T("info_frequency"))
        self.row_pings = _InfoRow(T("info_pings"))
        self.row_samples = _InfoRow(T("info_samples"))
        self.row_time = _InfoRow(T("info_time_range"))

        for row in [self.row_sonar, self.row_freq, self.row_pings,
                    self.row_samples, self.row_time]:
            layout.addWidget(row)

        layout.addStretch()

    def update_info(self, ds_Sv):
        """更新文件信息"""
        if ds_Sv is None:
            return
        self.row_freq.set_value("--")
        if "frequency_nominal" in ds_Sv:
            frequencies = ds_Sv["frequency_nominal"].values.ravel()
            self.row_freq.set_value(" / ".join(dict.fromkeys(
                f"{float(freq) / 1000:g} kHz" for freq in frequencies
            )))
        if "ping_time" in ds_Sv:
            n_pings = len(ds_Sv["ping_time"])
            self.row_pings.set_value(str(n_pings))
            times = ds_Sv["ping_time"].values
            if len(times) > 1:
                self.row_time.set_value(f"{str(times[0])[:19]}\n~ {str(times[-1])[:19]}")
        if "range_sample" in ds_Sv:
            n_samples = len(ds_Sv["range_sample"])
            self.row_samples.set_value(str(n_samples))


class ProcessingTab(QWidget):
    """处理参数标签页"""

    noise_params_changed = Signal(dict)
    bottom_params_changed = Signal(dict)
    school_params_changed = Signal(dict)
    integration_params_changed = Signal(dict)
    real_sed_params_changed = Signal(dict)
    surface_line_changed = Signal(float)
    detect_schools_clicked = Signal()
    stats_clicked = Signal()
    quality_check_clicked = Signal()
    multifreq_clicked = Signal()
    sv_stats_clicked = Signal()
    transect_split_clicked = Signal()
    integration_clicked = Signal()
    real_sed_clicked = Signal()
    detect_bottom_clicked = Signal()
    draw_bottom_clicked = Signal()
    update_bottom_clicked = Signal()
    apply_all_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._presets = self._load_presets()
        self._settings = QSettings("Echopype", "FishAcoustics")

        container = QWidget()
        layout = QVBoxLayout(container)
        self._content_container = container
        self._content_layout = layout
        layout.setSpacing(8)
        layout.setContentsMargins(8, 8, 8, 8)

        # ── Channel（ESP3 Processing 页顶部）──
        channel_group = self.channel_group = QGroupBox(T("info_frequency"))
        channel_layout = QHBoxLayout(channel_group)
        channel_layout.setContentsMargins(8, 12, 8, 8)
        self.combo_channel = QComboBox()
        self.combo_channel.setObjectName("channelCombo")
        self.combo_channel.setMinimumWidth(160)
        self.combo_channel.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_channel.setMinimumContentsLength(12)
        self.combo_channel.setToolTip(T("channel_combo_tip"))
        channel_layout.addWidget(self.combo_channel, 1)
        layout.addWidget(channel_group)

        # ── 预设配置 ──
        preset_group = self.preset_group = QGroupBox(T("preset_group"))
        preset_layout = QHBoxLayout()
        preset_layout.setSpacing(6)
        preset_layout.setContentsMargins(8, 12, 8, 8)

        self.combo_preset = QComboBox()
        for key, preset in self._presets.items():
            self.combo_preset.addItem(preset["name"], key)
            self.combo_preset.setItemData(
                self.combo_preset.count() - 1, preset.get("description", ""), Qt.ToolTipRole
            )

        self.btn_load_preset = QPushButton(T("preset_load"))
        self.btn_load_preset.clicked.connect(self._on_load_preset)

        self.btn_save_preset = QPushButton(T("preset_save"))
        self.btn_save_preset.clicked.connect(self._on_save_preset)

        preset_layout.addWidget(self.combo_preset, 1)
        preset_layout.addWidget(self.btn_load_preset)
        preset_layout.addWidget(self.btn_save_preset)
        preset_group.setLayout(preset_layout)
        layout.addWidget(preset_group)

        # ── 噪声去除参数 ──
        self.noise_group = QGroupBox(T("noise_group"))
        noise_layout = QFormLayout()
        noise_layout.setSpacing(6)
        noise_layout.setContentsMargins(8, 12, 8, 8)

        self.spin_ping_num = QSpinBox()
        self.spin_ping_num.setRange(1, 100)
        self.spin_ping_num.setValue(5)

        self.spin_range_num = QSpinBox()
        self.spin_range_num.setRange(1, 100)
        self.spin_range_num.setValue(10)

        self.spin_snr = QDoubleSpinBox()
        self.spin_snr.setRange(0, 30)
        self.spin_snr.setValue(3.0)
        self.spin_snr.setSuffix(" dB")
        self.chk_noise_enabled = QCheckBox(T("noise_policy_enabled"))
        self.chk_noise_enabled.setToolTip(T("noise_policy_tip"))
        self.chk_noise_enabled.setTristate(True)

        noise_layout.addRow(T("noise_ping_num"), self.spin_ping_num)
        noise_layout.addRow(T("noise_range_num"), self.spin_range_num)
        noise_layout.addRow(T("noise_snr_threshold"), self.spin_snr)
        noise_layout.addRow(self.chk_noise_enabled)
        self.noise_group.setLayout(noise_layout)
        layout.addWidget(self.noise_group)

        self.spin_ping_num.valueChanged.connect(self._emit_noise_params)
        self.spin_range_num.valueChanged.connect(self._emit_noise_params)
        self.spin_snr.valueChanged.connect(self._emit_noise_params)

        # ── 表线设置 ──
        surface_group = self.surface_group = QGroupBox(T("surface_group"))
        surface_layout = QFormLayout()
        surface_layout.setSpacing(6)
        surface_layout.setContentsMargins(8, 12, 8, 8)

        self.spin_surface = QDoubleSpinBox()
        self.spin_surface.setRange(0, 50)
        self.spin_surface.setValue(2.0)
        self.spin_surface.setSuffix(" m")
        surface_layout.addRow(T("surface_depth"), self.spin_surface)
        surface_group.setLayout(surface_layout)
        layout.addWidget(surface_group)

        self.spin_surface.valueChanged.connect(
            lambda v: self.surface_line_changed.emit(float(v))
        )

        # ── 底部检测参数 ──
        bottom_group = self.bottom_group = QGroupBox(T("bottom_group"))
        self.bottom_layout = QFormLayout()
        self.bottom_layout.setSpacing(6)
        self.bottom_layout.setContentsMargins(8, 12, 8, 8)

        self.combo_bottom_method = QComboBox()
        self.combo_bottom_method.addItems(["basic", "enhanced", "afsc"])
        self.combo_bottom_method.setCurrentText("enhanced")
        self.combo_bottom_method.currentTextChanged.connect(self._on_bottom_method_changed)
        self.bottom_layout.addRow(T("bottom_method"), self.combo_bottom_method)

        self.combo_bottom_source = QComboBox()
        self.combo_bottom_source.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_bottom_source.setMinimumContentsLength(12)
        self.combo_bottom_source.addItem(T("bottom_source_corrected"), "Sv_corrected")
        self.combo_bottom_source.addItem(T("bottom_source_raw"), "Sv")
        self.bottom_layout.addRow(T("bottom_source"), self.combo_bottom_source)

        self.spin_search_min = QDoubleSpinBox()
        self.spin_search_min.setRange(0.0, 500.0)
        self.spin_search_min.setValue(2.0)
        self.spin_search_min.setSuffix(" m")
        self.bottom_layout.addRow(T("bottom_search_min"), self.spin_search_min)
        self.spin_search_max = QDoubleSpinBox()
        self.spin_search_max.setRange(0.0, 5000.0)
        self.spin_search_max.setValue(0.0)
        self.spin_search_max.setSuffix(" m")
        self.spin_search_max.setSpecialValueText(T("bottom_search_max_auto"))
        self.bottom_layout.addRow(T("bottom_search_max"), self.spin_search_max)
        self.spin_bottom_offset = QDoubleSpinBox()
        self.spin_bottom_offset.setRange(0.0, 50.0)
        self.spin_bottom_offset.setValue(0.5)
        self.spin_bottom_offset.setSuffix(" m")
        self.bottom_layout.addRow(T("bottom_offset_m"), self.spin_bottom_offset)

        self.spin_bottom_thr = QDoubleSpinBox()
        self.spin_bottom_thr.setRange(-70, -20)
        self.spin_bottom_thr.setValue(-40.0)
        self.spin_bottom_thr.setSuffix(" dB")
        self.bottom_layout.addRow(T("bottom_sv_threshold"), self.spin_bottom_thr)
        self.spin_peak_thr = QDoubleSpinBox()
        self.spin_peak_thr.setRange(-80, -10)
        self.spin_peak_thr.setValue(-40.0)
        self.spin_peak_thr.setSuffix(" dB")
        self.bottom_layout.addRow(T("bottom_peak_threshold"), self.spin_peak_thr)
        self.spin_backstep = QDoubleSpinBox()
        self.spin_backstep.setRange(0.0, 100.0)
        self.spin_backstep.setValue(25.0)
        self.spin_backstep.setSuffix(" dB")
        self.bottom_layout.addRow(T("bottom_backstep"), self.spin_backstep)
        self.spin_max_slope = QDoubleSpinBox()
        self.spin_max_slope.setRange(0.05, 50.0)
        self.spin_max_slope.setValue(2.0)
        self.spin_max_slope.setSuffix(" m/ping")
        self.bottom_layout.addRow(T("bottom_max_slope"), self.spin_max_slope)

        self.bottom_advanced_button = QToolButton()
        self.bottom_advanced_button.setText(T("advanced_parameters"))
        self.bottom_advanced_button.setCheckable(True)
        self.bottom_advanced_button.setChecked(False)
        self.bottom_advanced_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.bottom_advanced_button.setArrowType(Qt.RightArrow)
        self.bottom_layout.addRow(self.bottom_advanced_button)
        self.bottom_advanced_body = QWidget()
        self.bottom_advanced_layout = QFormLayout(self.bottom_advanced_body)
        self.bottom_advanced_layout.setContentsMargins(12, 2, 2, 2)

        self.spin_disc_thr = QDoubleSpinBox()
        self.spin_disc_thr.setRange(-80, -10)
        self.spin_disc_thr.setValue(-50.0)
        self.spin_disc_thr.setSuffix(" dB")
        self.bottom_advanced_layout.addRow(T("bottom_disc_threshold"), self.spin_disc_thr)
        self.spin_sat_thr = QDoubleSpinBox()
        self.spin_sat_thr.setRange(-80, -10)
        self.spin_sat_thr.setValue(-60.0)
        self.spin_sat_thr.setSuffix(" dB")
        self.bottom_advanced_layout.addRow(T("bottom_sat_threshold"), self.spin_sat_thr)
        self.spin_smooth_window = QSpinBox()
        self.spin_smooth_window.setRange(1, 50)
        self.spin_smooth_window.setValue(11)
        self.bottom_advanced_layout.addRow(T("bottom_smoothing_window"), self.spin_smooth_window)
        self.spin_window_len = QSpinBox()
        self.spin_window_len.setRange(1, 50)
        self.spin_window_len.setValue(11)
        self.bottom_advanced_layout.addRow(T("bottom_window_len"), self.spin_window_len)
        self.spin_min_echo_length = QDoubleSpinBox()
        self.spin_min_echo_length.setRange(0.0, 20.0)
        self.spin_min_echo_length.setValue(0.0)
        self.spin_min_echo_length.setSuffix(" m")
        self.bottom_advanced_layout.addRow(T("bottom_min_echo_length"), self.spin_min_echo_length)
        self.chk_second_echo_suppression = QCheckBox(T("bottom_second_echo_suppression"))
        self.chk_second_echo_suppression.setChecked(True)
        self.bottom_advanced_layout.addRow(self.chk_second_echo_suppression)
        self.spin_val_window = QSpinBox()
        self.spin_val_window.setRange(1, 100)
        self.spin_val_window.setValue(15)
        self.bottom_advanced_layout.addRow(T("bottom_validation_window"), self.spin_val_window)
        self.spin_val_thr = QDoubleSpinBox()
        self.spin_val_thr.setRange(1.0, 20.0)
        self.spin_val_thr.setValue(3.0)
        self.bottom_advanced_layout.addRow(T("bottom_validation_threshold"), self.spin_val_thr)
        self.spin_max_dropout_pings = QSpinBox()
        self.spin_max_dropout_pings.setRange(0, 200)
        self.spin_max_dropout_pings.setValue(10)
        self.bottom_advanced_layout.addRow(T("bottom_max_dropout_pings"), self.spin_max_dropout_pings)
        self.spin_bin_skip_from_surface = QSpinBox()
        self.spin_bin_skip_from_surface.setRange(0, 5000)
        self.spin_bin_skip_from_surface.setValue(200)
        self.bottom_advanced_layout.addRow(T("bottom_bin_skip"), self.spin_bin_skip_from_surface)
        self.bottom_layout.addRow(self.bottom_advanced_body)
        self.bottom_advanced_body.hide()
        self.bottom_advanced_button.toggled.connect(self._toggle_bottom_advanced)

        self.btn_detect_bottom = QPushButton(T("btn_detect_bottom"))
        self.btn_detect_bottom.setProperty("cssClass", "primary")
        self.btn_draw_bottom = QPushButton(T("btn_draw_bottom"))
        self.btn_update_bottom = QPushButton(T("btn_update_bottom"))
        btn_layout = QHBoxLayout()
        btn_layout.addWidget(self.btn_detect_bottom)
        btn_layout.addWidget(self.btn_draw_bottom)
        btn_layout.addWidget(self.btn_update_bottom)
        self.bottom_layout.addRow(btn_layout)
        self.btn_detect_bottom.clicked.connect(self.detect_bottom_clicked)
        self.btn_draw_bottom.clicked.connect(self.draw_bottom_clicked)
        self.btn_update_bottom.clicked.connect(self.update_bottom_clicked)
        bottom_group.setLayout(self.bottom_layout)
        layout.addWidget(bottom_group)
        self._on_bottom_method_changed("enhanced")
        # ── 鱼群检测参数 ──
        self.school_group = QGroupBox(T("school_group"))
        self.school_layout = QFormLayout()
        self.school_layout.setSpacing(6)
        self.school_layout.setContentsMargins(8, 12, 8, 8)

        def _pair_row(defaults, depth_key, ping_key):
            """创建 [depth, ping] 双 spin 行，返回 (行控件, depth spin, ping spin)"""
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(4)
            s_depth = QDoubleSpinBox()
            s_depth.setRange(0.1, 100)
            s_depth.setValue(defaults[0])
            s_depth.setDecimals(1)
            s_depth.setSuffix(" m")
            s_depth.setToolTip(T(depth_key))
            s_ping = QDoubleSpinBox()
            s_ping.setRange(0.1, 100)
            s_ping.setValue(defaults[1])
            s_ping.setDecimals(1)
            s_ping.setToolTip(T(ping_key))
            h.addWidget(s_depth, 1)
            h.addWidget(s_ping, 1)
            return row, s_depth, s_ping

        # 检测方法选择
        self.combo_school_method = QComboBox()
        self.combo_school_method.addItems(["echoview", "advanced"])
        self.combo_school_method.currentTextChanged.connect(self._on_school_method_changed)
        self.school_layout.addRow(T("school_method"), self.combo_school_method)

        # echoview 方法参数
        self.spin_school_thr = QDoubleSpinBox()
        self.spin_school_thr.setRange(-100, 0)
        self.spin_school_thr.setValue(-55.0)
        self.spin_school_thr.setSuffix(" dB")
        self.school_layout.addRow(T("school_sv_threshold"), self.spin_school_thr)

        pair_row, self.spin_mincan_depth, self.spin_mincan_ping = _pair_row(
            (3.0, 10.0), "school_mincan_depth", "school_mincan_ping")
        self.school_layout.addRow(T("school_mincan"), pair_row)

        pair_row, self.spin_maxlink_depth, self.spin_maxlink_ping = _pair_row(
            (3.0, 15.0), "school_maxlink_depth", "school_maxlink_ping")
        self.school_layout.addRow(T("school_maxlink"), pair_row)

        pair_row, self.spin_minsho_depth, self.spin_minsho_ping = _pair_row(
            (3.0, 15.0), "school_minsho_depth", "school_minsho_ping")
        self.school_layout.addRow(T("school_minsho"), pair_row)

        # advanced 方法参数折叠在低频参数组内，保留当前控件值。
        self.school_advanced_button = QToolButton()
        self.school_advanced_button.setText(T("advanced_parameters"))
        self.school_advanced_button.setCheckable(True)
        self.school_advanced_button.setChecked(False)
        self.school_advanced_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.school_advanced_button.setArrowType(Qt.RightArrow)
        self.school_advanced_body = QWidget()
        advanced_layout = QFormLayout(self.school_advanced_body)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_layout.setSpacing(6)
        self.school_layout.addRow(self.school_advanced_button)
        self.school_layout.addRow(self.school_advanced_body)
        self.school_advanced_body.hide()

        self.spin_min_threshold = QDoubleSpinBox()
        self.spin_min_threshold.setRange(-100, 0)
        self.spin_min_threshold.setValue(-60.0)
        self.spin_min_threshold.setSuffix(" dB")
        advanced_layout.addRow(T("school_min_threshold"), self.spin_min_threshold)

        self.spin_max_depth_dist = QDoubleSpinBox()
        self.spin_max_depth_dist.setRange(0.01, 10)
        self.spin_max_depth_dist.setValue(0.1)
        self.spin_max_depth_dist.setDecimals(2)
        self.spin_max_depth_dist.setSuffix(" m")
        advanced_layout.addRow(T("school_max_depth_dist"), self.spin_max_depth_dist)

        self.spin_max_ping_dist = QSpinBox()
        self.spin_max_ping_dist.setRange(1, 100)
        self.spin_max_ping_dist.setValue(1)
        advanced_layout.addRow(T("school_max_ping_dist"), self.spin_max_ping_dist)

        self.spin_max_time_gap = QSpinBox()
        self.spin_max_time_gap.setRange(1, 200)
        self.spin_max_time_gap.setValue(20)
        advanced_layout.addRow(T("school_max_time_gap"), self.spin_max_time_gap)

        self.spin_min_shoal_pings = QSpinBox()
        self.spin_min_shoal_pings.setRange(1, 100)
        self.spin_min_shoal_pings.setValue(3)
        advanced_layout.addRow(T("school_min_shoal_pings"), self.spin_min_shoal_pings)

        self.spin_min_shoal_height = QDoubleSpinBox()
        self.spin_min_shoal_height.setRange(0.01, 10)
        self.spin_min_shoal_height.setValue(0.5)
        self.spin_min_shoal_height.setDecimals(2)
        self.spin_min_shoal_height.setSuffix(" m")
        advanced_layout.addRow(T("school_min_shoal_height"), self.spin_min_shoal_height)

        # 检测按钮（始终可见）
        self.btn_detect_schools = QPushButton(T("btn_detect_schools"))
        self.btn_detect_schools.setProperty("cssClass", "primary")
        self.school_layout.addRow(self.btn_detect_schools)
        self.school_advanced_button.toggled.connect(self._toggle_school_advanced)

        self.school_group.setLayout(self.school_layout)
        layout.addWidget(self.school_group)

        self.btn_detect_schools.clicked.connect(self.detect_schools_clicked)

        # 初始按默认方法（echoview）显示对应参数
        self._on_school_method_changed(self.combo_school_method.currentText())

        # ── 回声积分 ──
        self.integration_group = QGroupBox(T("integration_group"))
        integration_layout = QFormLayout()
        integration_layout.setSpacing(6)
        integration_layout.setContentsMargins(8, 12, 8, 8)

        self.combo_integration_esu = QComboBox()
        self.combo_integration_esu.addItems([
            T("integration_esu_pings"),
            T("integration_esu_distance"),
        ])
        self.combo_integration_esu.currentIndexChanged.connect(self._on_esu_type_changed)
        integration_layout.addRow(T("integration_esu_type"), self.combo_integration_esu)

        self.spin_integration_esu_size = QDoubleSpinBox()
        self.spin_integration_esu_size.setRange(1.0, 1000000.0)
        self.spin_integration_esu_size.setValue(500.0)
        self.spin_integration_esu_size.setDecimals(0)
        integration_layout.addRow(T("integration_esu_size"), self.spin_integration_esu_size)

        self.spin_integration_ts_default = QDoubleSpinBox()
        self.spin_integration_ts_default.setRange(-80.0, 0.0)
        self.spin_integration_ts_default.setValue(-30.0)
        self.spin_integration_ts_default.setSuffix(" dB")
        integration_layout.addRow(T("integration_ts_default"), self.spin_integration_ts_default)

        self.spin_integration_layer_width = QDoubleSpinBox()
        self.spin_integration_layer_width.setRange(0.5, 100.0)
        self.spin_integration_layer_width.setValue(5.0)
        self.spin_integration_layer_width.setSingleStep(0.5)
        self.spin_integration_layer_width.setSuffix(" m")
        integration_layout.addRow(T("integration_layer_width"), self.spin_integration_layer_width)

        self.spin_integration_min_thr = QDoubleSpinBox()
        self.spin_integration_min_thr.setRange(-150.0, 0.0)
        self.spin_integration_min_thr.setValue(-70.0)
        self.spin_integration_min_thr.setSuffix(" dB")
        integration_layout.addRow(T("integration_min_threshold"), self.spin_integration_min_thr)

        self.spin_integration_max_thr = QDoubleSpinBox()
        self.spin_integration_max_thr.setRange(-150.0, 0.0)
        self.spin_integration_max_thr.setValue(0.0)
        self.spin_integration_max_thr.setSuffix(" dB")
        integration_layout.addRow(T("integration_max_threshold"), self.spin_integration_max_thr)

        self.btn_integration = QPushButton(T("btn_integration"))
        self.btn_integration.setProperty("cssClass", "primary")
        self.btn_integration.clicked.connect(self.integration_clicked)
        integration_layout.addRow(self.btn_integration)

        self.integration_group.setLayout(integration_layout)
        layout.addWidget(self.integration_group)

        # ── 质量检查 ──
        self.btn_quality = QPushButton(T("btn_quality_check"))
        self.btn_quality.clicked.connect(self.quality_check_clicked)

        # ── 多频分析 ──
        self.btn_multifreq = QPushButton(T("btn_multifreq"))
        self.btn_multifreq.clicked.connect(self.multifreq_clicked)

        btn_layout2 = QHBoxLayout()
        btn_layout2.addWidget(self.btn_quality)
        btn_layout2.addWidget(self.btn_multifreq)
        layout.addLayout(btn_layout2)

        # ── 真实 SED（分裂波束）──
        self.real_sed_group = QGroupBox(T("single_target_real_group"))
        real_sed_layout = QFormLayout()
        real_sed_layout.setSpacing(6)
        real_sed_layout.setContentsMargins(8, 12, 8, 8)

        self.spin_rs_threshold = QDoubleSpinBox()
        self.spin_rs_threshold.setRange(-150.0, 0.0)
        self.spin_rs_threshold.setValue(-50.0)
        self.spin_rs_threshold.setDecimals(1)
        self.spin_rs_threshold.setSuffix(" dB")
        real_sed_layout.addRow(T("st_real_ts_threshold"), self.spin_rs_threshold)

        self.spin_rs_pldl = QDoubleSpinBox()
        self.spin_rs_pldl.setRange(1.0, 30.0)
        self.spin_rs_pldl.setValue(6.0)
        self.spin_rs_pldl.setSuffix(" dB")
        real_sed_layout.addRow(T("st_real_pldl"), self.spin_rs_pldl)

        self.spin_rs_min_pulse = QDoubleSpinBox()
        self.spin_rs_min_pulse.setRange(0.1, 5.0)
        self.spin_rs_min_pulse.setValue(0.8)
        self.spin_rs_min_pulse.setDecimals(2)
        real_sed_layout.addRow(T("st_real_min_norm_pulse"), self.spin_rs_min_pulse)

        self.spin_rs_max_pulse = QDoubleSpinBox()
        self.spin_rs_max_pulse.setRange(0.1, 10.0)
        self.spin_rs_max_pulse.setValue(1.5)
        self.spin_rs_max_pulse.setDecimals(2)
        real_sed_layout.addRow(T("st_real_max_norm_pulse"), self.spin_rs_max_pulse)

        self.spin_rs_angle_std = QDoubleSpinBox()
        self.spin_rs_angle_std.setRange(0.1, 5.0)
        self.spin_rs_angle_std.setValue(0.6)
        self.spin_rs_angle_std.setSuffix(" deg")
        real_sed_layout.addRow(T("st_real_max_angle_std"), self.spin_rs_angle_std)

        self.spin_rs_beam_comp = QDoubleSpinBox()
        self.spin_rs_beam_comp.setRange(0.0, 12.0)
        self.spin_rs_beam_comp.setValue(3.0)
        self.spin_rs_beam_comp.setSuffix(" dB")
        real_sed_layout.addRow(T("st_real_max_beam_comp"), self.spin_rs_beam_comp)

        self.spin_rs_min_depth = QDoubleSpinBox()
        self.spin_rs_min_depth.setRange(0.0, 2000.0)
        self.spin_rs_min_depth.setValue(0.0)
        self.spin_rs_min_depth.setSuffix(" m")
        real_sed_layout.addRow(T("st_real_min_depth"), self.spin_rs_min_depth)

        self.spin_rs_max_depth = QDoubleSpinBox()
        self.spin_rs_max_depth.setRange(0.0, 5000.0)
        self.spin_rs_max_depth.setValue(200.0)
        self.spin_rs_max_depth.setSuffix(" m")
        real_sed_layout.addRow(T("st_real_max_depth"), self.spin_rs_max_depth)

        self.btn_real_sed = QPushButton(T("btn_real_sed"))
        self.btn_real_sed.setProperty("cssClass", "primary")
        self.btn_real_sed.clicked.connect(self.real_sed_clicked)
        real_sed_layout.addRow(self.btn_real_sed)

        self.real_sed_group.setLayout(real_sed_layout)
        layout.addWidget(self.real_sed_group)

        # ── Sv 统计摘要 ──
        self.btn_sv_stats = QPushButton(T("btn_sv_stats"))
        self.btn_sv_stats.clicked.connect(self.sv_stats_clicked)

        # ── Transect 分段 ──
        self.btn_transect = QPushButton(T("btn_transect_split"))
        self.btn_transect.clicked.connect(self.transect_split_clicked)

        btn_layout4 = QHBoxLayout()
        btn_layout4.addWidget(self.btn_sv_stats)
        btn_layout4.addWidget(self.btn_transect)
        layout.addLayout(btn_layout4)

        layout.addStretch()
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(container)

        # 恢复上次配置
        self._restore_settings()
        self._connect_parameter_signals()

    def _load_presets(self) -> dict:
        """加载预设配置文件"""
        try:
            if PRESETS_FILE.exists():
                with open(PRESETS_FILE, 'r', encoding='utf-8') as f:
                    data = yaml.safe_load(f)
                presets = data.get("presets", {})
                for preset in presets.values():
                    # 旧版和自定义预设没有翻译键，保留文件中的原文。
                    for field in ("name", "description"):
                        key = preset.get(f"{field}_key")
                        if key and (text := T(key)) != key:
                            preset[field] = text
                return presets
        except Exception:
            pass
        return {"default": {"name": T("fileset_default_name"), "description": ""}}

    def _on_load_preset(self):
        """加载选中的预设配置"""
        preset_key = self.combo_preset.currentData()
        if preset_key and preset_key in self._presets:
            preset = self._presets[preset_key]
            config = {
                "processing": preset.get("processing", {}),
                "school_detection": preset.get("school_detection", {}),
            }
            self.load_from_config(config)
            QMessageBox.information(self, T("preset_loaded"),
                                    T("preset_loaded_msg", name=preset['name']))

    def _on_save_preset(self):
        """保存当前配置为自定义预设"""
        config = self.get_all_config()
        custom_presets = self._settings.value("custom_presets", {})
        if not isinstance(custom_presets, dict):
            custom_presets = {}
        custom_presets["custom"] = {
            "name": T("fileset_default_name"),
            "description": "",
            **config,
        }
        self._settings.setValue("custom_presets", custom_presets)
        QMessageBox.information(self, T("preset_saved"), T("preset_saved_msg"))

    def _restore_settings(self):
        """恢复上次保存的配置"""
        try:
            config = self._settings.value("last_config")
            if config and isinstance(config, dict):
                self.load_from_config(config)
        except Exception:
            pass

    def save_settings(self):
        """保存当前配置到QSettings"""
        config = self.get_all_config()
        self._settings.setValue("last_config", config)

    def _on_esu_type_changed(self, index):
        """EDSU 类型切换时更新大小单位（pings 无单位 / distance 米）"""
        if index == 1:  # distance
            self.spin_integration_esu_size.setSuffix(" m")
            self.spin_integration_esu_size.setDecimals(1)
        else:
            self.spin_integration_esu_size.setSuffix("")
            self.spin_integration_esu_size.setDecimals(0)

    def _emit_noise_params(self):
        self.noise_params_changed.emit({
            "ping_num": self.spin_ping_num.value(),
            "range_sample_num": self.spin_range_num.value(),
            "SNR_threshold": f"{self.spin_snr.value()}dB",
        })

    def _connect_parameter_signals(self):
        """将各功能参数控件连接到独立变更信号。"""
        bottom_widgets = [
            self.combo_bottom_method,
            self.combo_bottom_source,
            self.spin_bottom_thr,
            self.spin_peak_thr,
            self.spin_disc_thr,
            self.spin_sat_thr,
            self.spin_val_window,
            self.spin_val_thr,
            self.spin_smooth_window,
            self.spin_search_min,
            self.spin_window_len,
            self.spin_backstep,
            self.spin_search_max,
            self.spin_bottom_offset,
            self.spin_max_slope,
            self.spin_min_echo_length,
            self.chk_second_echo_suppression,
            self.spin_max_dropout_pings,
            self.spin_bin_skip_from_surface,
        ]
        for widget in bottom_widgets:
            signal = (
                widget.currentTextChanged
                if isinstance(widget, QComboBox)
                else (widget.toggled if isinstance(widget, QCheckBox) else widget.valueChanged)
            )
            signal.connect(self._emit_bottom_params)

        school_widgets = [
            self.combo_school_method,
            self.spin_school_thr,
            self.spin_mincan_depth,
            self.spin_mincan_ping,
            self.spin_maxlink_depth,
            self.spin_maxlink_ping,
            self.spin_minsho_depth,
            self.spin_minsho_ping,
            self.spin_min_threshold,
            self.spin_max_depth_dist,
            self.spin_max_ping_dist,
            self.spin_max_time_gap,
            self.spin_min_shoal_pings,
            self.spin_min_shoal_height,
        ]
        for widget in school_widgets:
            signal = (
                widget.currentTextChanged
                if isinstance(widget, QComboBox)
                else widget.valueChanged
            )
            signal.connect(self._emit_school_params)

        integration_widgets = [
            self.combo_integration_esu,
            self.spin_integration_esu_size,
            self.spin_integration_ts_default,
            self.spin_integration_layer_width,
            self.spin_integration_min_thr,
            self.spin_integration_max_thr,
        ]
        for widget in integration_widgets:
            signal = (
                widget.currentTextChanged
                if isinstance(widget, QComboBox)
                else widget.valueChanged
            )
            signal.connect(self._emit_integration_params)

        real_sed_widgets = [
            self.spin_rs_threshold,
            self.spin_rs_pldl,
            self.spin_rs_min_pulse,
            self.spin_rs_max_pulse,
            self.spin_rs_angle_std,
            self.spin_rs_beam_comp,
            self.spin_rs_min_depth,
            self.spin_rs_max_depth,
        ]
        for widget in real_sed_widgets:
            widget.valueChanged.connect(self._emit_real_sed_params)

    def _emit_bottom_params(self, *_args):
        self.bottom_params_changed.emit(self.get_bottom_config())

    def _emit_school_params(self, *_args):
        self.school_params_changed.emit(self.get_school_config())

    def _emit_integration_params(self, *_args):
        self.integration_params_changed.emit(self.get_integration_config())

    def _emit_real_sed_params(self, *_args):
        self.real_sed_params_changed.emit(self.get_real_sed_config())

    def get_noise_config(self) -> dict:
        return {
            "ping_num": self.spin_ping_num.value(),
            "range_sample_num": self.spin_range_num.value(),
            "SNR_threshold": f"{self.spin_snr.value()}dB",
        }

    def get_school_config(self) -> dict:
        return {
            "method": self.combo_school_method.currentText(),
            "thr": self.spin_school_thr.value(),
            "mincan": [self.spin_mincan_depth.value(), self.spin_mincan_ping.value()],
            "maxlink": [self.spin_maxlink_depth.value(), self.spin_maxlink_ping.value()],
            "minsho": [self.spin_minsho_depth.value(), self.spin_minsho_ping.value()],
            "min_threshold": self.spin_min_threshold.value(),
            "max_depth_distance": self.spin_max_depth_dist.value(),
            "max_ping_distance": self.spin_max_ping_dist.value(),
            "max_time_gap": self.spin_max_time_gap.value(),
            "min_shoal_pings": self.spin_min_shoal_pings.value(),
            "min_shoal_height": self.spin_min_shoal_height.value(),
        }

    def _on_school_method_changed(self, method: str):
        """鱼群检测方法切换：只显示当前方法对应的参数。"""
        echoview_visible = method == "echoview"
        for row in range(1, 5):
            self.school_layout.setRowVisible(row, echoview_visible)
        advanced_visible = method == "advanced"
        self.school_layout.setRowVisible(5, advanced_visible)
        self.school_layout.setRowVisible(6, advanced_visible and self.school_advanced_button.isChecked())

    def _toggle_school_advanced(self, expanded: bool) -> None:
        self.school_advanced_button.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        visible = expanded and self.combo_school_method.currentText() == "advanced"
        self.school_layout.setRowVisible(6, visible)

    def _on_bottom_method_changed(self, method: str):
        """按方法显隐参数行；高级内容由独立折叠开关控制。"""
        for widget in (self.combo_bottom_method, self.combo_bottom_source, self.spin_search_min,
                       self.spin_search_max, self.spin_bottom_offset, self.bottom_advanced_button):
            self.bottom_layout.setRowVisible(widget, True)
        for widget, visible in ((self.spin_bottom_thr, method == "basic"),
                                (self.spin_peak_thr, method in ("enhanced", "afsc")),
                                (self.spin_backstep, method in ("enhanced", "afsc")),
                                (self.spin_max_slope, method in ("enhanced", "afsc"))):
            self.bottom_layout.setRowVisible(widget, visible)
        self._toggle_bottom_advanced(self.bottom_advanced_button.isChecked())

    def _toggle_bottom_advanced(self, expanded: bool) -> None:
        self.bottom_advanced_button.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.bottom_layout.setRowVisible(self.bottom_advanced_body, expanded)
        method = self.combo_bottom_method.currentText()
        for widget, visible in (
            (self.spin_disc_thr, method == "enhanced"),
            (self.spin_sat_thr, method == "enhanced"),
            (self.spin_smooth_window, method == "enhanced"),
            (self.spin_window_len, method == "afsc"),
            (self.spin_min_echo_length, method == "enhanced"),
            (self.chk_second_echo_suppression, method in ("enhanced", "afsc")),
            (self.spin_val_window, method in ("enhanced", "afsc")),
            (self.spin_val_thr, method in ("enhanced", "afsc")),
            (self.spin_max_dropout_pings, method in ("enhanced", "afsc")),
            (self.spin_bin_skip_from_surface, method == "basic"),
        ):
            self.bottom_advanced_layout.setRowVisible(widget, expanded and visible)

    def get_bottom_config(self) -> dict:
        return {
            "method": self.combo_bottom_method.currentText(),
            "source": self.combo_bottom_source.currentData(),
            "search_max": self.spin_search_max.value() or None,
            "offset_m": self.spin_bottom_offset.value(),
            "threshold": self.spin_bottom_thr.value(),
            "bin_skip_from_surface": self.spin_bin_skip_from_surface.value(),
            "peak_threshold": self.spin_peak_thr.value(),
            "discrimination_threshold": self.spin_disc_thr.value(),
            "saturation_threshold": self.spin_sat_thr.value(),
            "validation_window": self.spin_val_window.value(),
            "validation_threshold": self.spin_val_thr.value(),
            "smoothing_window": self.spin_smooth_window.value(),
            "search_min": self.spin_search_min.value(),
            "window_len": self.spin_window_len.value(),
            "backstep": self.spin_backstep.value(),
            "max_slope_m_per_ping": self.spin_max_slope.value(),
            "min_echo_length_m": self.spin_min_echo_length.value(),
            "second_echo_suppression": self.chk_second_echo_suppression.isChecked(),
            "max_dropout_pings": self.spin_max_dropout_pings.value(),
        }

    def get_integration_config(self) -> dict:
        """获取回声积分配置"""
        esu_map = {0: "pings", 1: "distance"}
        return {
            "esu_type": esu_map.get(self.combo_integration_esu.currentIndex(), "pings"),
            "esu_size": self.spin_integration_esu_size.value(),
            "layer_width": self.spin_integration_layer_width.value(),
            "min_threshold": self.spin_integration_min_thr.value(),
            "max_threshold": self.spin_integration_max_thr.value(),
            "ts_default": self.spin_integration_ts_default.value(),
        }

    def get_real_sed_config(self) -> dict:
        """获取真实 SED 配置"""
        return {
            "ts_threshold_db": self.spin_rs_threshold.value(),
            "pldl_db": self.spin_rs_pldl.value(),
            "min_norm_pulse": self.spin_rs_min_pulse.value(),
            "max_norm_pulse": self.spin_rs_max_pulse.value(),
            "max_angle_std_deg": self.spin_rs_angle_std.value(),
            "max_beam_comp_db": self.spin_rs_beam_comp.value(),
            "min_depth_m": self.spin_rs_min_depth.value(),
            "max_depth_m": self.spin_rs_max_depth.value(),
        }

    def load_from_config(self, config: dict):
        """从配置字典加载参数"""
        proc = config.get("processing", {})
        noise = proc.get("noise_removal", {})
        if "ping_num" in noise:
            self.spin_ping_num.setValue(noise["ping_num"])
        if "range_sample_num" in noise:
            self.spin_range_num.setValue(noise["range_sample_num"])
        if "SNR_threshold" in noise:
            val = float(str(noise["SNR_threshold"]).replace("dB", "").strip())
            self.spin_snr.setValue(val)

        bottom = proc.get("bottom_detection", {})
        source_index = self.combo_bottom_source.findData(bottom.get("source", "Sv_corrected"))
        if source_index >= 0:
            self.combo_bottom_source.setCurrentIndex(source_index)
        self.spin_search_max.setValue(float(bottom.get("search_max") or 0.0))
        self.spin_bottom_offset.setValue(float(bottom.get("offset_m", 0.5)))
        self.spin_max_slope.setValue(float(bottom.get("max_slope_m_per_ping", 2.0)))
        self.spin_min_echo_length.setValue(float(bottom.get("min_echo_length_m", 0.0)))
        self.chk_second_echo_suppression.setChecked(bool(bottom.get("second_echo_suppression", True)))
        self.spin_max_dropout_pings.setValue(int(bottom.get("max_dropout_pings", 10)))
        self.spin_bin_skip_from_surface.setValue(int(bottom.get("bin_skip_from_surface", 200)))
        if "threshold" in bottom:
            self.spin_bottom_thr.setValue(bottom["threshold"])
        if "method" in bottom:
            idx = self.combo_bottom_method.findText(bottom["method"])
            if idx >= 0:
                self.combo_bottom_method.setCurrentIndex(idx)
        if "peak_threshold" in bottom:
            self.spin_peak_thr.setValue(bottom["peak_threshold"])
        if "discrimination_threshold" in bottom:
            self.spin_disc_thr.setValue(bottom["discrimination_threshold"])
        if "saturation_threshold" in bottom:
            self.spin_sat_thr.setValue(bottom["saturation_threshold"])
        if "validation_window" in bottom:
            self.spin_val_window.setValue(int(bottom["validation_window"]))
        if "validation_threshold" in bottom:
            self.spin_val_thr.setValue(bottom["validation_threshold"])
        if "smoothing_window" in bottom:
            self.spin_smooth_window.setValue(int(bottom["smoothing_window"]))
        if "search_min" in bottom:
            self.spin_search_min.setValue(bottom["search_min"])
        if "window_len" in bottom:
            self.spin_window_len.setValue(int(bottom["window_len"]))
        if "backstep" in bottom:
            self.spin_backstep.setValue(bottom["backstep"])

        school = config.get("school_detection", {})
        if "method" in school:
            idx = self.combo_school_method.findText(school["method"])
            if idx >= 0:
                self.combo_school_method.setCurrentIndex(idx)
        if "thr" in school:
            self.spin_school_thr.setValue(school["thr"])
        for key, spins in (
            ("mincan", (self.spin_mincan_depth, self.spin_mincan_ping)),
            ("maxlink", (self.spin_maxlink_depth, self.spin_maxlink_ping)),
            ("minsho", (self.spin_minsho_depth, self.spin_minsho_ping)),
        ):
            if key in school:
                pair = school[key]
                spins[0].setValue(float(pair[0]))
                spins[1].setValue(float(pair[1]))
        if "min_threshold" in school:
            self.spin_min_threshold.setValue(school["min_threshold"])
        if "max_depth_distance" in school:
            self.spin_max_depth_dist.setValue(school["max_depth_distance"])
        if "max_ping_distance" in school:
            self.spin_max_ping_dist.setValue(int(school["max_ping_distance"]))
        if "max_time_gap" in school:
            self.spin_max_time_gap.setValue(int(school["max_time_gap"]))
        if "min_shoal_pings" in school:
            self.spin_min_shoal_pings.setValue(int(school["min_shoal_pings"]))
        if "min_shoal_height" in school:
            self.spin_min_shoal_height.setValue(school["min_shoal_height"])

        surface = config.get("surface_line", {})
        if "depth_m" in surface:
            self.spin_surface.setValue(surface["depth_m"])

        integ = config.get("integration", {})
        if "esu_type" in integ:
            esu_map = {"pings": 0, "distance": 1}
            self.combo_integration_esu.setCurrentIndex(esu_map.get(integ["esu_type"], 0))
        if "esu_size" in integ:
            self.spin_integration_esu_size.setValue(float(integ["esu_size"]))
        if "layer_width" in integ:
            self.spin_integration_layer_width.setValue(float(integ["layer_width"]))
        if "min_threshold" in integ:
            self.spin_integration_min_thr.setValue(float(integ["min_threshold"]))
        if "max_threshold" in integ:
            self.spin_integration_max_thr.setValue(float(integ["max_threshold"]))
        if "ts_default" in integ:
            self.spin_integration_ts_default.setValue(float(integ["ts_default"]))

        rs = config.get("single_target_real", {})
        if "ts_threshold_db" in rs:
            self.spin_rs_threshold.setValue(float(rs["ts_threshold_db"]))
        if "pldl_db" in rs:
            self.spin_rs_pldl.setValue(float(rs["pldl_db"]))
        if "min_norm_pulse" in rs:
            self.spin_rs_min_pulse.setValue(float(rs["min_norm_pulse"]))
        if "max_norm_pulse" in rs:
            self.spin_rs_max_pulse.setValue(float(rs["max_norm_pulse"]))
        if "max_angle_std_deg" in rs:
            self.spin_rs_angle_std.setValue(float(rs["max_angle_std_deg"]))
        if "max_beam_comp_db" in rs:
            self.spin_rs_beam_comp.setValue(float(rs["max_beam_comp_db"]))
        if "min_depth_m" in rs:
            self.spin_rs_min_depth.setValue(float(rs["min_depth_m"]))
        if "max_depth_m" in rs:
            self.spin_rs_max_depth.setValue(float(rs["max_depth_m"]))

    def get_all_config(self) -> dict:
        """获取所有配置参数"""
        return {
            "processing": {
                "noise_removal": self.get_noise_config(),
                "bottom_detection": self.get_bottom_config(),
            },
            "school_detection": self.get_school_config(),
            "integration": self.get_integration_config(),
            "single_target_real": self.get_real_sed_config(),
            "surface_line": {"depth_m": self.spin_surface.value()},
        }


class StatsTab(QWidget):
    """统计结果标签页"""

    integration_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(8, 8, 8, 8)

        # ── 鱼群列表 ──
        schools_group = QGroupBox(T("stats_school_list"))
        schools_layout = QVBoxLayout()
        schools_layout.setContentsMargins(8, 12, 8, 8)

        self.table = QTableWidget()
        headers = T("school_headers")
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setVisible(False)

        self.school_empty_hint = QLabel(T("schools_empty_hint"))
        self.school_empty_hint.setObjectName("schoolsEmptyHint")
        self.school_empty_hint.setWordWrap(True)
        schools_layout.addWidget(self.table)
        schools_layout.addWidget(self.school_empty_hint)
        self.table.hide()
        schools_group.setLayout(schools_layout)
        layout.addWidget(schools_group, 1)

        # 信息页只显示摘要，完整结果集中在积分页。
        integ_group = QGroupBox(T("tab_echo_integration"))
        integ_layout = QVBoxLayout()
        integ_layout.setContentsMargins(8, 10, 8, 8)
        integ_layout.setSpacing(6)
        self.integration_summary = QLabel(T("integration_empty_short"))
        self.integration_summary.setObjectName("integrationSummary")
        self.integration_summary.setWordWrap(True)
        self.integration_button = QPushButton(T("integration_view_results"))
        self.integration_button.setObjectName("integrationViewResults")
        self.integration_button.clicked.connect(self.integration_requested)
        integ_layout.addWidget(self.integration_summary)
        integ_layout.addWidget(self.integration_button, 0, Qt.AlignLeft)
        integ_group.setLayout(integ_layout)
        layout.addWidget(integ_group)

    def update_integration(self, df) -> None:
        """刷新积分结果预览表。"""
        if df is None or getattr(df, "empty", True):
            self.integration_summary.setText(T("integration_empty_short"))
            return
        self.integration_summary.setText(T("integration_summary", n=len(df)))

    def update_schools(self, schools_df):
        """更新鱼群列表"""
        if schools_df is None or schools_df.empty:
            self.table.setRowCount(0)
            self.table.hide()
            self.school_empty_hint.show()
            return
        self.table.show()
        self.school_empty_hint.hide()
        self.table.setRowCount(len(schools_df))
        for i, (_, row) in enumerate(schools_df.iterrows()):
            self.table.setItem(i, 0, QTableWidgetItem(str(row.get("school_id", ""))))
            self.table.setItem(i, 1, QTableWidgetItem(
                f"{row.get('ping_start', '')} ~ {row.get('ping_end', '')}"))
            self.table.setItem(i, 2, QTableWidgetItem(
                f"{row.get('depth_start', 0):.1f} ~ {row.get('depth_end', 0):.1f} m"))
            self.table.setItem(i, 3, QTableWidgetItem(f"{row.get('area', 0):.1f}"))
            self.table.setItem(i, 4, QTableWidgetItem(f"{row.get('mean_sv', 0):.1f} dB"))
            self.table.setItem(i, 5, QTableWidgetItem(f"{row.get('centroid_depth', 0):.1f} m"))


class DisplaySettingsPanel(QWidget):
    """Echogram 显示设置，和处理参数分离，修改后立即更新画面。"""

    display_params_changed = Signal(str, float, float)
    grid_overlay_toggled = Signal(bool)
    grid_alpha_changed = Signal(float)
    grid_labels_toggled = Signal(bool)
    line_widths_changed = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QFormLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        self.combo_cmap = QComboBox()
        self.combo_cmap.setObjectName("displayColorMap")
        self.combo_cmap.addItems(["jet", "viridis", "inferno", "gray"])
        layout.addRow(T("toolbar_color"), self.combo_cmap)

        self.spin_vmin = QDoubleSpinBox()
        self.spin_vmin.setObjectName("displayVmin")
        self.spin_vmin.setRange(-100.0, 0.0)
        self.spin_vmin.setValue(-70.0)
        self.spin_vmin.setSuffix(" dB")
        layout.addRow(T("toolbar_sv_min"), self.spin_vmin)

        self.spin_vmax = QDoubleSpinBox()
        self.spin_vmax.setObjectName("displayVmax")
        self.spin_vmax.setRange(-100.0, 0.0)
        self.spin_vmax.setValue(-20.0)
        self.spin_vmax.setSuffix(" dB")
        layout.addRow(T("toolbar_sv_max"), self.spin_vmax)

        self.chk_grid_overlay = QCheckBox(T("show_grid_overlay"))
        self.chk_grid_overlay.setObjectName("chkGridOverlay")
        self.chk_grid_overlay.setChecked(True)
        self.chk_grid_overlay.setToolTip(T("grid_overlay_hint"))
        layout.addRow(self.chk_grid_overlay)
        self.chk_grid_overlay.toggled.connect(self.grid_overlay_toggled)

        self.grid_alpha = QSlider(Qt.Horizontal)
        self.grid_alpha.setRange(0, round(MAX_GRID_ALPHA * 100))
        self.lbl_grid_alpha = QLabel()
        opacity = QHBoxLayout()
        opacity.addWidget(self.grid_alpha, 1)
        opacity.addWidget(self.lbl_grid_alpha)
        layout.addRow(T("grid_opacity"), opacity)
        self.grid_alpha.valueChanged.connect(self._opacity_changed)

        self.chk_grid_labels = QCheckBox(T("show_grid_labels"))
        self.chk_grid_labels.toggled.connect(self.grid_labels_toggled)
        layout.addRow(self.chk_grid_labels)

        self.spin_bottom_width = QDoubleSpinBox()
        self.spin_surface_width = QDoubleSpinBox()
        for spin, label in ((self.spin_bottom_width, "bottom_width"),
                            (self.spin_surface_width, "surface_width")):
            spin.setDecimals(1)
            spin.setRange(*LINE_WIDTH_RANGE)
            spin.setSingleStep(.2)
            spin.setSuffix(T("width_unit"))
            layout.addRow(T(label), spin)
            spin.valueChanged.connect(self._widths_changed)

        self.btn_reset_display = QPushButton(T("reset_display"))
        self.btn_reset_display.setToolTip(T("reset_display_hint"))
        self.btn_reset_display.clicked.connect(self.reset_style)
        layout.addRow(self.btn_reset_display)
        self.reset_style()

        self.combo_cmap.currentTextChanged.connect(self._emit_changed)
        self.spin_vmin.valueChanged.connect(self._emit_changed)
        self.spin_vmax.valueChanged.connect(self._emit_changed)

    def _opacity_changed(self, value):
        self.lbl_grid_alpha.setText(T("grid_percent", value=value))
        self.grid_alpha_changed.emit(value / 100)

    def _widths_changed(self):
        self.line_widths_changed.emit(self.spin_bottom_width.value(), self.spin_surface_width.value())

    def reset_style(self):
        """仅重置叠加样式，保留当前项目的色图、dB 范围和网格开关。"""
        self.grid_alpha.setValue(round(DEFAULT_GRID_ALPHA * 100))
        self.chk_grid_labels.setChecked(True)
        self.spin_bottom_width.setValue(DEFAULT_BOTTOM_WIDTH)
        self.spin_surface_width.setValue(DEFAULT_SURFACE_WIDTH)

    def bind_settings(self, settings: QSettings):
        """主窗口启用持久化后调用，先恢复再监听，避免加载时覆盖其他项。"""
        self.grid_alpha.setValue(round(100 * settings.value(
            "display/gridAlpha", DEFAULT_GRID_ALPHA, type=float
        )))
        self.chk_grid_labels.setChecked(settings.value("display/gridLabels", True, type=bool))
        self.spin_bottom_width.setValue(settings.value(
            "display/bottomWidth", DEFAULT_BOTTOM_WIDTH, type=float
        ))
        self.spin_surface_width.setValue(settings.value(
            "display/surfaceWidth", DEFAULT_SURFACE_WIDTH, type=float
        ))
        self.grid_alpha_changed.connect(lambda alpha: settings.setValue("display/gridAlpha", alpha))
        self.grid_labels_toggled.connect(lambda show: settings.setValue("display/gridLabels", show))
        self.spin_bottom_width.valueChanged.connect(
            lambda width: settings.setValue("display/bottomWidth", width)
        )
        self.spin_surface_width.valueChanged.connect(
            lambda width: settings.setValue("display/surfaceWidth", width)
        )

    def _emit_changed(self, *_args):
        vmin = min(self.spin_vmin.value(), self.spin_vmax.value() - 0.1)
        vmax = max(self.spin_vmax.value(), self.spin_vmin.value() + 0.1)
        self.display_params_changed.emit(self.combo_cmap.currentText(), vmin, vmax)

    def set_values(self, cmap: str, vmin: float, vmax: float) -> None:
        """同步工具栏的显示设置，避免两处 UI 状态不一致。"""
        self.combo_cmap.blockSignals(True)
        self.spin_vmin.blockSignals(True)
        self.spin_vmax.blockSignals(True)
        self.combo_cmap.setCurrentText(cmap)
        self.spin_vmin.setValue(vmin)
        self.spin_vmax.setValue(vmax)
        self.combo_cmap.blockSignals(False)
        self.spin_vmin.blockSignals(False)
        self.spin_vmax.blockSignals(False)


class AccordionSection(QWidget):
    """参考图风格的可折叠属性区块，内容仍由现有参数控件提供。"""

    def __init__(self, title: str, icon_name: str, content: QWidget, parent=None):
        super().__init__(parent)
        self.setObjectName("accordionSection")
        self._content = content

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.header = QToolButton(self)
        self.header.setObjectName("accordionHeader")
        self.header.setText(title)
        self.header.setIcon(icon(icon_name))
        self.header.setIconSize(QSize(16, 16))
        self.header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.header.setArrowType(Qt.DownArrow)
        self.header.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.header.setCheckable(True)
        self.header.setChecked(True)
        self.header.setToolTip(title)
        self.header.toggled.connect(self.set_expanded)
        layout.addWidget(self.header)

        self.body = QWidget(self)
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(6, 6, 6, 8)
        body_layout.setSpacing(6)
        body_layout.addWidget(content)
        layout.addWidget(self.body)

    def set_expanded(self, expanded: bool) -> None:
        self.header.setChecked(expanded)
        self.header.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.body.setVisible(expanded)
        self.header.setProperty("expanded", expanded)
        self.header.style().unpolish(self.header)
        self.header.style().polish(self.header)


class OffsetLineDialog(QDialog):
    def __init__(self, lines, active_id, parent=None):
        super().__init__(parent)
        self.setWindowTitle(T("line_create_offset"))
        form = QFormLayout(self)
        self.base = QComboBox()
        for line in lines:
            self.base.addItem(line.name, line.id)
        index = self.base.findData(active_id)
        self.base.setCurrentIndex(index if index >= 0 else max(0, self.base.findData("bottom")))
        form.addRow(T("line_base"), self.base)
        self.name = QLineEdit()
        form.addRow(T("line_name"), self.name)
        self.offset = QDoubleSpinBox()
        self.offset.setRange(-10000, 10000)
        self.offset.setValue(-0.5)
        form.addRow(T("line_distance"), self.offset)
        self.color = QPushButton()
        self.color.clicked.connect(self._choose_color)
        self._set_color(QColor("#F59E0B"))
        form.addRow(T("line_color"), self.color)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _choose_color(self):
        color = QColorDialog.getColor(QColor(self.color.text()), self)
        if color.isValid():
            self._set_color(color)

    def _set_color(self, color):
        self.color.setText(color.name())
        self.color.setIcon(_line_swatch(color))


def _line_swatch(color):
    swatch = QPixmap(14, 14)
    swatch.fill(QColor(color))
    return QIcon(swatch)


class PropertyPanel(QWidget):
    """右侧属性面板 — ESP3 任务页：Processing / Echo Int. / Lines / Display / Results"""

    noise_params_changed = Signal(dict)
    bottom_params_changed = Signal(dict)
    school_params_changed = Signal(dict)
    integration_params_changed = Signal(dict)
    real_sed_params_changed = Signal(dict)
    surface_line_changed = Signal(float)
    detect_schools_clicked = Signal()
    stats_clicked = Signal()
    quality_check_clicked = Signal()
    multifreq_clicked = Signal()
    sv_stats_clicked = Signal()
    transect_split_clicked = Signal()
    integration_clicked = Signal()
    real_sed_clicked = Signal()
    detect_bottom_clicked = Signal()
    draw_bottom_clicked = Signal()
    update_bottom_clicked = Signal()
    apply_current_clicked = Signal()
    apply_all_clicked = Signal()
    export_clicked = Signal()
    integration_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PropertyPanel")

        self.file_info = FileInfoTab()
        self.display = DisplaySettingsPanel()
        self.processing = ProcessingTab()
        self.stats = StatsTab()

        for btn_name in (
            "btn_detect_schools",
            "btn_integration",
            "btn_real_sed",
            "btn_quality",
            "btn_multifreq",
            "btn_sv_stats",
            "btn_transect",
        ):
            btn = getattr(self.processing, btn_name, None)
            if btn is not None:
                btn.setProperty("cssClass", None)

        self._sections = {}
        self._tabs = QTabWidget()
        self._tabs.setObjectName("propertyTaskTabs")
        self._tabs.setDocumentMode(True)

        proc_page = QWidget()
        proc_layout = QVBoxLayout(proc_page)
        proc_layout.setContentsMargins(8, 8, 8, 8)
        proc_layout.setSpacing(8)
        for w in (
            self.processing.channel_group,
            self.processing.preset_group,
            self.processing.noise_group,
            self.processing.surface_group,
            self.processing.school_group,
        ):
            proc_layout.addWidget(self._take_processing_widget(w))
        proc_layout.addWidget(self._make_export_panel())
        proc_layout.addStretch()

        # 只滚动参数组，底部两个操作始终留在当前任务页内。
        self.proc_tab = QWidget()
        tab_layout = QVBoxLayout(self.proc_tab)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.setSpacing(0)
        self.proc_scroll = self._scroll_wrap(proc_page)
        tab_layout.addWidget(self.proc_scroll, 1)
        footer = QFrame()
        footer.setObjectName("stickyBar")
        apply_row = QVBoxLayout(footer)
        apply_row.setContentsMargins(8, 8, 8, 8)
        apply_row.setSpacing(5)
        self.btn_apply_current = QPushButton(T("btn_apply_current_short"))
        self.btn_apply_current.setToolTip(T("btn_apply_current_layer"))
        self.btn_apply_current.setObjectName("btnApplyCurrent")
        self.btn_apply_current.setProperty("cssClass", "primary")
        self.btn_apply_current.clicked.connect(self.apply_current_clicked)
        self.btn_apply_all = QPushButton(T("btn_apply_all_short"))
        self.btn_apply_all.setToolTip(T("btn_apply_all_layers"))
        self.btn_apply_all.setObjectName("btnApplyAll")
        self.btn_apply_all.clicked.connect(self.apply_all_clicked)
        apply_row.addWidget(self.btn_apply_current)
        apply_row.addWidget(self.btn_apply_all)
        tab_layout.addWidget(footer)
        self._tabs.addTab(self.proc_tab, T("task_processing"))
        self._tabs.setTabToolTip(0, T("tab_processing"))

        ei_page = QWidget()
        ei_layout = QVBoxLayout(ei_page)
        ei_layout.setContentsMargins(8, 8, 8, 8)
        ei_layout.setSpacing(8)
        ei_layout.addWidget(self._take_processing_widget(self.processing.integration_group))
        # 完整积分表只在本页显示；无结果时隐藏大块空表。
        self.ei_result_summary = QLabel(T("integration_empty_short"))
        self.ei_result_summary.setObjectName("eiResultSummary")
        self.ei_result_summary.setWordWrap(True)
        ei_layout.addWidget(self.ei_result_summary)
        self.ei_result_table = QTableWidget()
        self.ei_result_table.setObjectName("eiResultTable")
        self.ei_result_table.setAlternatingRowColors(True)
        self.ei_result_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.ei_result_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.ei_result_table.verticalHeader().setVisible(False)
        self.ei_result_table.horizontalHeader().setStretchLastSection(True)
        ei_layout.addWidget(self.ei_result_table, 1)
        self.ei_result_table.hide()
        ei_layout.addWidget(self._take_processing_widget(self.processing.real_sed_group))
        ei_layout.addStretch()
        self._tabs.addTab(self._scroll_wrap(ei_page), T("task_integration"))
        self._tabs.setTabToolTip(1, T("tab_echo_integration"))

        lines_page = QWidget()
        lines_layout = QVBoxLayout(lines_page)
        lines_layout.setContentsMargins(8, 8, 8, 8)
        lines_layout.setSpacing(8)
        lines_layout.addWidget(self._make_line_panel())
        lines_layout.addWidget(self._take_processing_widget(self.processing.bottom_group))
        lines_layout.addWidget(self._make_annotation_panel())
        lines_layout.addStretch()
        self._tabs.addTab(self._scroll_wrap(lines_page), T("task_lines"))
        self._tabs.setTabToolTip(2, T("tab_lines"))

        disp_page = QWidget()
        disp_layout = QVBoxLayout(disp_page)
        disp_layout.setContentsMargins(8, 8, 8, 8)
        disp_layout.setSpacing(8)
        disp_layout.addWidget(self.display)
        disp_layout.addStretch()
        self._tabs.addTab(self._scroll_wrap(disp_page), T("task_display"))
        self._tabs.setTabToolTip(3, T("panel_display_settings"))

        res_page = QWidget()
        res_layout = QVBoxLayout(res_page)
        res_layout.setContentsMargins(8, 8, 8, 8)
        res_layout.setSpacing(8)
        res_layout.addWidget(self.file_info)
        res_layout.addWidget(self.stats)
        res_layout.addStretch()
        self._tabs.addTab(self._scroll_wrap(res_page), T("task_info"))
        self._tabs.setTabToolTip(4, T("tab_file_info"))

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self._tabs)

        self.processing.noise_params_changed.connect(self.noise_params_changed)
        self.processing.bottom_params_changed.connect(self.bottom_params_changed)
        self.processing.school_params_changed.connect(self.school_params_changed)
        self.processing.integration_params_changed.connect(self.integration_params_changed)
        self.processing.real_sed_params_changed.connect(self.real_sed_params_changed)
        self.processing.surface_line_changed.connect(self.surface_line_changed)
        self.processing.detect_schools_clicked.connect(self.detect_schools_clicked)
        self.processing.stats_clicked.connect(self.stats_clicked)
        self.processing.detect_bottom_clicked.connect(self.detect_bottom_clicked)
        self.processing.draw_bottom_clicked.connect(self.draw_bottom_clicked)
        self.processing.update_bottom_clicked.connect(self.update_bottom_clicked)
        self.processing.quality_check_clicked.connect(self.quality_check_clicked)
        self.processing.multifreq_clicked.connect(self.multifreq_clicked)
        self.processing.sv_stats_clicked.connect(self.sv_stats_clicked)
        self.processing.transect_split_clicked.connect(self.transect_split_clicked)
        self.processing.integration_clicked.connect(self.integration_clicked)
        self.processing.real_sed_clicked.connect(self.real_sed_clicked)
        self.stats.integration_requested.connect(self.integration_requested)

    @staticmethod
    def _scroll_wrap(widget: QWidget) -> QScrollArea:
        # 窄侧栏让长表单行换行，避免参数与提示撑出页面。
        for form in widget.findChildren(QFormLayout):
            form.setRowWrapPolicy(QFormLayout.WrapLongRows)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        for label in widget.findChildren(QLabel):
            label.setWordWrap(True)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(widget)
        return scroll

    def _take_processing_widget(self, widget: QGroupBox) -> CollapsibleSection:
        # 保留五个任务页及其控件实例，只替换参数组的外层标题。
        section = CollapsibleSection(widget.title(), expanded=widget not in (
            self.processing.preset_group, self.processing.school_group, self.processing.real_sed_group,
        ))
        self._sections[widget] = section
        widget.setTitle("")
        widget.setProperty("collapsible", True)
        widget.layout().setContentsMargins(0, 0, 0, 0)
        section.body_layout.addWidget(widget)
        return section

    def _make_export_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(QLabel(T("panel_export_hint")))
        button = QPushButton(T("toolbar_export"))
        button.clicked.connect(self.export_clicked)
        layout.addWidget(button)
        return panel

    def _make_line_panel(self):
        section = CollapsibleSection(T("line_manage"))
        self.line_list = QListWidget()
        self.line_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.line_list.setTextElideMode(Qt.ElideRight)
        self.line_list.setAccessibleName(T("line_manage"))
        section.body_layout.addWidget(self.line_list)
        self.line_buttons = {}
        for keys in (("new", "offset", "rename"), ("color", "delete", "export"),
                     ("local",), ("fill", "erase")):
            row = QHBoxLayout()
            row.setSpacing(4)
            for key in keys:
                label = T("line_" + key)
                button = QPushButton(T("line_csv") if key == "export" else label)
                button.setToolTip(label)
                button.setStyleSheet("padding: 4px 5px;")
                self.line_buttons[key] = button
                row.addWidget(button)
            section.body_layout.addLayout(row)
        self.line_list.currentItemChanged.connect(self._update_line_buttons)
        self._update_line_buttons(None)
        return section

    def _update_line_buttons(self, item):
        target = item.data(Qt.UserRole) if item else None
        self.line_buttons["delete"].setEnabled(target not in (None, "surface", "zero"))
        self.line_buttons["rename"].setEnabled(target not in (None, "zero"))
        self.line_buttons["color"].setEnabled(target is not None)
        self.line_buttons["erase"].setEnabled(
            target not in (None, "zero") and item.checkState() == Qt.Checked
        )

    def set_lines(self, lines, active_id):
        with QSignalBlocker(self.line_list):
            self.line_list.clear()
            for line in lines:
                hint = (f"{lines.get(line.reference_id).name} {line.offset_m:+g} m"
                        if line.kind == "derived" else T("line_" + line.kind))
                item = QListWidgetItem(_line_swatch(line.color), f"{line.name}   ·   {hint}")
                item.setToolTip(item.text())
                item.setData(Qt.UserRole, line.id)
                item.setCheckState(Qt.Checked if line.visible else Qt.Unchecked)
                self.line_list.addItem(item)
                if line.id == active_id:
                    self.line_list.setCurrentItem(item)
            self.line_list.setFixedHeight(4 * self.line_list.sizeHintForRow(0) + 6)
        self._update_line_buttons(self.line_list.currentItem())

    def _make_annotation_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(QLabel(T("panel_annotation_tools_hint")))
        layout.addWidget(QLabel(T("panel_annotation_result_hint")))
        return panel

    def section_ids(self) -> tuple:
        return ("processing", "echo_integration", "lines", "display", "file_info")

    def configure_summary_view(self) -> None:
        """ESP3 任务页默认 Processing 首页；全部页签保持可达。"""
        self._tabs.setCurrentIndex(0)

    def set_channels(self, channels) -> None:
        """刷新通道列表；二元组格式为（显示标签，原始通道 ID）。"""
        combo = self.processing.combo_channel
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for ch in channels or ():
            if isinstance(ch, (tuple, list)) and len(ch) == 2:
                combo.addItem(str(ch[0]), str(ch[1]))
            else:
                combo.addItem(str(ch), str(ch))
        if current is not None:
            idx = combo.findData(current)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        combo.blockSignals(False)

    def update_integration_preview(self, df) -> None:
        """更新积分页主表和信息页摘要。"""
        self.stats.update_integration(df)
        if df is None or getattr(df, "empty", True):
            self.ei_result_table.setRowCount(0)
            self.ei_result_table.setColumnCount(0)
            self.ei_result_summary.setText(T("integration_empty_short"))
            self.ei_result_table.hide()
            return
        cols = list(df.columns)
        self.ei_result_table.setColumnCount(len(cols))
        self.ei_result_table.setHorizontalHeaderLabels([str(c) for c in cols])
        rows = min(len(df), 200)
        self.ei_result_table.setRowCount(rows)
        for r in range(rows):
            for c, col in enumerate(cols):
                val = df.iloc[r, c]
                text = f"{val:.4g}" if isinstance(val, float) else str(val)
                self.ei_result_table.setItem(r, c, QTableWidgetItem(text))
        self.ei_result_summary.setText(T("integration_summary", n=len(df)))
        self.ei_result_table.show()

    def show_task(self, kind: str) -> None:
        """把右栏切到对应 ESP3 任务页。"""
        tab_index = {
            "noise": 0,
            "schools": 0,
            "processing": 0,
            "integration": 1,
            "sed": 1,
            "echo_integration": 1,
            "bottom": 2,
            "region": 2,
            "lines": 2,
            "display": 3,
            "file_info": 4,
            "stats": 4,
        }.get(kind, 0)
        self._tabs.setCurrentIndex(tab_index)
        group = {"noise": "noise", "schools": "school", "integration": "integration",
                 "sed": "real_sed", "bottom": "bottom", "sv": "channel"}.get(kind)
        if group:
            section = self._sections[getattr(self.processing, f"{group}_group")]
            section.set_expanded(True)
            scroll = self.proc_scroll if tab_index == 0 else self._tabs.currentWidget()
            scroll.ensureWidgetVisible(section.header)

    def save_settings(self):
        self.processing.save_settings()

    def get_all_config(self) -> dict:
        return self.processing.get_all_config()
