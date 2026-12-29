"""国际化(i18n)模块 — 支持中/英文界面切换

使用方式:
    from src.gui.i18n import T, set_language, get_language

    # 获取当前语言的文本
    title = T("app_title")

    # 切换语言
    set_language("en")  # 切换到英文
    set_language("zh")  # 切换到中文（默认）
"""

from PySide6.QtCore import QObject, Signal


class _LanguageEvents(QObject):
    changed = Signal()


language_events = _LanguageEvents()
_current_language = "zh"

# ═══════════════════════════════════════════════════════════════
# 文本字典
# ═══════════════════════════════════════════════════════════════

_TEXTS = {
    # 工作台导航与紧凑任务页
    "nav_files": {"zh": "调查文件", "en": "Survey Files"},
    "nav_thumbnail_empty": {"zh": "加载数据后显示导航", "en": "Load data to show navigation"},
    "nav_variables": {"zh": "数据图层", "en": "Data Layers"},
    "nav_actions": {"zh": "快捷操作", "en": "Quick Actions"},
    "nav_no_project": {"zh": "当前无项目", "en": "No project open"},
    "nav_empty_hint": {"zh": "导入 .raw 数据或打开 .ep 项目以开始分析。", "en": "Import .raw data or open an .ep project to begin."},
    "nav_files_hint": {"zh": "源文件按加载顺序列出；悬停查看完整路径。", "en": "Source files in loading order. Hover to view the full path."},
    "nav_action_survey": {"zh": "调查信息", "en": "Survey Info"},
    "nav_action_import": {"zh": "导入", "en": "Import"},
    "nav_action_quality": {"zh": "质控", "en": "Quality"},
    "nav_action_region": {"zh": "区域", "en": "Region"},
    "nav_action_integration": {"zh": "积分", "en": "Integrate"},
    "nav_action_save": {"zh": "保存", "en": "Save"},
    "nav_survey": {"zh": "淡水调查", "en": "Freshwater Survey"},
    "nav_unsaved": {"zh": "尚未保存项目", "en": "Project not saved yet"},
    "nav_busy": {"zh": "正在处理数据，请等待当前任务完成。", "en": "Processing data. Please wait for the current task."},
    "nav_results_ready": {"zh": "已有分析结果", "en": "Analysis results available"},
    "nav_pending": {"zh": "待检查质量与分析区域", "en": "Review quality and analysis region"},
    "nav_stale": {"zh": "待重算：{items}", "en": "Recompute: {items}"},
    "list_separator": {"zh": "、 ", "en": ", "},
    "result_noise": {"zh": "去噪", "en": "Noise removal"},
    "result_bottom": {"zh": "底线", "en": "Bottom"},
    "result_schools": {"zh": "鱼群", "en": "Schools"},
    "result_integration": {"zh": "积分", "en": "Integration"},
    "result_real_sed": {"zh": "SED", "en": "SED"},
    "nav_single_channel": {"zh": "单通道", "en": "Single channel"},
    "nav_region_active": {"zh": "已限定分析区域", "en": "Selected region"},
    "nav_full_column": {
        "zh": "全水柱（积分仍应用表线深度）",
        "en": "Full water column (integration uses the surface line)",
    },
    "nav_analysis": {
        "zh": "分析通道：{channel}\n分析变量：{variable} · {region}\nEDSU：{size} {unit} · 层宽 {width} m",
        "en": (
            "Channel: {channel}\nVariable: {variable} · {region}\n"
            "EDSU: {size} {unit} · Layer width: {width} m"
        ),
    },
    "nav_loaded": {"zh": "{count} 个源文件 · {status}", "en": "{count} source files · {status}"},
    "task_processing": {"zh": "处理", "en": "Processing"},
    "task_integration": {"zh": "积分", "en": "Integration"},
    "line_drawing": {"zh": "绘制线段: {name}", "en": "Drawing line: {name}"},
    "line_add_title": {"zh": "新增线段", "en": "Add Line"},
    "line_base_title": {"zh": "线段基准", "en": "Line Reference"},
    "line_offset_title": {"zh": "线段偏移", "en": "Line Offset"},
    "line_need_pair": {"zh": "请先创建或检测至少两条线段。", "en": "Create or detect at least two lines first."},
    "line_bad_length": {
        "zh": "线段 {line} 点数异常：得到 {actual}，预期 {expected}",
        "en": "Line {line} has {actual} points. Expected {expected}.",
    },
    "line_updated": {"zh": "线段已更新：{name}", "en": "Line updated: {name}"},
    "line_manage": {"zh": "线段管理", "en": "Line management"},
    "line_new": {"zh": "新增", "en": "New"},
    "line_offset": {"zh": "偏移线...", "en": "Offset..."},
    "line_create_offset": {"zh": "生成偏移线...", "en": "Create offset line..."},
    "line_rename": {"zh": "重命名", "en": "Rename"},
    "line_color": {"zh": "改色", "en": "Color"},
    "line_delete": {"zh": "删除", "en": "Delete"},
    "line_csv": {"zh": "导出底线 CSV", "en": "Bottom CSV"},
    "line_export": {"zh": "导出底线 CSV", "en": "Export bottom CSV"},
    "line_local": {"zh": "局部重检底线", "en": "Re-detect selection"},
    "line_fill": {"zh": "插值补全断线", "en": "Fill gaps"},
    "line_erase": {"zh": "擦除选中段", "en": "Erase range"},
    "line_name": {"zh": "线段名称", "en": "Line name"},
    "line_base": {"zh": "参考线", "en": "Base line"},
    "line_distance": {"zh": "偏移 (m，正数向下)", "en": "Offset (m, positive down)"},
    "line_zero": {"zh": "基准", "en": "Reference"},
    "line_manual": {"zh": "手绘", "en": "Manual"},
    "line_detected": {"zh": "检测", "en": "Detected"},
    "line_select_range": {"zh": "请先在检查模式框选至少两个 ping。", "en": "Drag a box over at least two pings in Inspect mode."},
    "line_show_bottom": {"zh": "请先在列表中勾选底线。", "en": "Show the bottom line in the list first."},
    "line_missing": {"zh": "请先选择可编辑的线段。", "en": "Select an editable line first."},
    "line_no_bottom": {"zh": "暂无底线，请先检测或绘制。", "en": "Detect or draw a bottom line first."},
    "line_no_gaps": {"zh": "没有可插值的内部断点。", "en": "No internal gaps to fill."},
    "line_empty": {"zh": "选中段已为空。", "en": "The selection is already empty."},
    "line_length_error": {"zh": "底线检测结果与选区长度不符。", "en": "Bottom result length does not match the selection."},
    "line_redetected": {"zh": "已更新底线 {total} 个 ping，有效 {n} 个。", "en": "Updated {total} bottom pings, {n} valid."},
    "line_erased": {"zh": "已擦除 {n} 个 ping。", "en": "Erased {n} pings."},
    "line_filled": {"zh": "已补全 {n} 个 ping。", "en": "Filled {n} pings."},
    "line_exported": {"zh": "底线已导出至 {path}", "en": "Bottom exported to {path}"},
    "line_stale": {"zh": "通道或线段已变更，已丢弃过期结果，请重新运行。", "en": "Channel or lines changed. Stale result discarded. Run again."},
    "task_lines": {"zh": "线段", "en": "Lines"},
    "task_display": {"zh": "显示", "en": "Display"},
    "task_info": {"zh": "信息", "en": "Info"},
    "btn_apply_current_short": {"zh": "应用到当前图层", "en": "Apply current"},
    "btn_apply_all_short": {"zh": "保存当前参数", "en": "Save settings"},
    "btn_apply_all_layers": {"zh": "保存当前通道参数；计算需手动启动", "en": "Save this channel's settings; start analysis manually"},
    "sed_view": {"zh": "单体目标声图", "en": "Single target echogram"},
    "sed_vertical": {"zh": "上下分屏", "en": "Stack vertically"},
    "sed_horizontal": {"zh": "左右分屏", "en": "Split side by side"},
    "sed_close": {"zh": "收起单体目标声图", "en": "Hide single target echogram"},
    "sed_title": {"zh": "单体目标 TS (dB)", "en": "Single targets · TS (dB)"},
    "sed_count": {"zh": "{n:,} 个目标", "en": "Targets · {n:,}"},
    "sed_box": {"zh": "框选统计", "en": "Box Stats"},
    "sed_box_hint": {"zh": "拖动框选目标，或按住 Shift 拖动临时框选",
                     "en": "Drag to select targets, or hold Shift while dragging."},
    "sed_stats": {"zh": "单体目标框选统计", "en": "Selected target statistics"},
    "sed_empty": {"zh": "框内没有单体目标，请重新框选。", "en": "No targets here. Try another area."},
    "sed_mean": {"zh": "平均 TS（线性域）", "en": "Mean TS (linear power)"},
    "sed_median": {"zh": "TS 中位数", "en": "Median TS"},
    "sed_min": {"zh": "最小 TS", "en": "Minimum TS"},
    "sed_max": {"zh": "最大 TS", "en": "Maximum TS"},
    "sed_depth_hist": {"zh": "深度分布 (m)", "en": "Depth distribution (m)"},
    "sed_ts_hist": {"zh": "TS 分布 (dB)", "en": "TS distribution (dB)"},
    "sed_frequency": {"zh": "目标数", "en": "Count"},
    "sed_stats_close": {"zh": "关闭", "en": "Close"},
    "sed_legend_title": {"zh": "TS 色标", "en": "TS color scale"},
    "sed_legend_hint": {"zh": "按补偿后 TS 着色，右键调整范围。", "en": "Compensated TS. Right-click to adjust the range."},
    "sed_angles": {"zh": "偏角", "en": "Angles"},
    "sed_norm": {"zh": "归一化脉宽", "en": "Norm pulse"},
    "sed_ts": {"zh": "TS", "en": "TS"},
    "scale_dialog": {"zh": "{unit} 图例显示设置", "en": "{unit} color scale"},
    "scale_min": {"zh": "{unit} 最小值 (dB)", "en": "Minimum {unit} (dB)"},
    "scale_max": {"zh": "{unit} 最大值 (dB)", "en": "Maximum {unit} (dB)"},
    "scale_error": {"zh": "{unit} 最小值必须小于最大值", "en": "Minimum {unit} must be below maximum."},
    "scale_apply": {"zh": "应用", "en": "Apply"},
    "scale_ok": {"zh": "确定", "en": "OK"},
    "scale_cancel": {"zh": "取消", "en": "Cancel"},
    "legend_title": {"zh": "Sv 色标", "en": "Sv Color Scale"},
    "legend_hint": {"zh": "Sv（dB）；灰色表示无数据。右键修改显示设置。", "en": "Sv (dB); gray indicates no data. Right-click to change display settings."},
    "legend_no_data": {"zh": "无数据", "en": "No data"},
    # ── 应用级 ──
    "app_title": {
        "zh": "Echogram — 鱼类声学资源评估系统",
        "en": "Echogram — Fish Acoustic Resource Assessment System",
    },
    "app_version": {
        "zh": "2.0.1",
        "en": "2.0.1",
    },
    "about_title": {
        "zh": "关于 Echogram",
        "en": "About Echogram",
    },
    "about_html": {
        "zh": (
            "<h3>Echogram</h3>"
            "<p>鱼类声学资源评估系统 v2.0.1</p>"
            "<p>基于 echopype + PySide6 + OpenGL</p>"
            "<p>参照 Echoview 界面设计</p>"
            "<hr>"
            "<p><b>功能:</b></p>"
            "<ul>"
            "<li>EK80 多频段 raw 数据批量导入</li>"
            "<li>Sv 校准 + 噪声去除 + 底部检测</li>"
            "<li>鱼群自动识别</li>"
            "<li>密度/生物量估算</li>"
            "<li>高性能 OpenGL echogram 渲染</li>"
            "</ul>"
        ),
        "en": (
            "<h3>Echogram</h3>"
            "<p>Fish Acoustic Resource Assessment System v2.0.1</p>"
            "<p>Built on echopype + PySide6 + OpenGL</p>"
            "<p>UI inspired by Echoview</p>"
            "<hr>"
            "<p><b>Features:</b></p>"
            "<ul>"
            "<li>EK80 multi-frequency raw data batch import</li>"
            "<li>Sv calibration + noise removal + bottom detection</li>"
            "<li>Automatic school detection</li>"
            "<li>High-performance OpenGL echogram rendering</li>"
            "</ul>"
        ),
    },

    # ── 菜单栏 ──
    "menu_file": {"zh": "文件(&F)", "en": "&File"},
    "menu_edit": {"zh": "编辑(&E)", "en": "&Edit"},
    "menu_view": {"zh": "显示(&V)", "en": "&View"},
    "menu_process": {"zh": "处理(&P)", "en": "&Process"},
    "menu_analysis": {"zh": "分析(&A)", "en": "&Analysis"},
    "menu_help": {"zh": "帮助(&H)", "en": "&Help"},

    # 文件菜单
    "new_project": {"zh": "新建项目...", "en": "New Project..."},
    "open_project": {"zh": "打开项目...", "en": "Open Project..."},
    "save_project": {"zh": "保存项目", "en": "Save Project"},
    "recent_projects": {"zh": "最近打开的项目", "en": "Recent Projects"},
    "recent_empty": {"zh": "（无最近项目）", "en": "(No recent projects)"},
    "import_raw_files": {"zh": "导入 Raw 文件...", "en": "Import Raw Files..."},
    "open_config": {"zh": "打开配置文件...", "en": "Open Config..."},
    "save_config": {"zh": "保存配置...", "en": "Save Config..."},
    "menu_survey": {"zh": "调查信息...", "en": "Survey Information..."},
    "menu_manifest": {"zh": "导出已保存项目的复现说明...", "en": "Export Saved Project Manifest..."},
    "menu_replay": {"zh": "按已保存快照重算积分...", "en": "Recompute Integration from Saved Snapshot..."},
    "menu_lines": {"zh": "线段设置", "en": "Lines"},
    "menu_line_manager": {"zh": "线段管理...", "en": "Manage Lines..."},
    "menu_detect_bottom": {"zh": "底线检测...", "en": "Detect Bottom..."},
    "menu_data": {"zh": "数据", "en": "Data"},
    "menu_noise": {"zh": "噪声去除...", "en": "Noise Removal..."},
    "menu_schools": {"zh": "鱼群检测...", "en": "School Detection..."},
    "menu_echo_integration": {"zh": "回声积分...", "en": "Echo Integration..."},
    "menu_sed": {"zh": "SED 单体目标检测...", "en": "Single Target Detection (SED)..."},
    "menu_quality": {"zh": "质量检查", "en": "Quality Check"},
    "menu_sv_stats": {"zh": "Sv 统计", "en": "Sv Statistics"},
    "survey_name": {"zh": "调查名称：", "en": "Survey name:"},
    "survey_region": {"zh": "水域 / 调查地点：", "en": "Water body / survey site:"},
    "manifest_title": {"zh": "复现说明", "en": "Project Manifest"},
    "manifest_save_first": {
        "zh": "请先保存项目；说明对应磁盘上的已保存快照。",
        "en": "Save the project first. The manifest describes the snapshot on disk.",
    },
    "manifest_export": {"zh": "导出已保存快照说明", "en": "Export Saved Snapshot Manifest"},
    "manifest_exported": {
        "zh": "已导出已保存快照说明：{path}",
        "en": "Saved snapshot manifest exported to {path}",
    },
    "replay_title": {"zh": "快照重算", "en": "Recompute from Snapshot"},
    "replay_save_first": {
        "zh": "请先保存项目。重算使用已保存的参数和区域，结果写入独立目录。",
        "en": "Save first. Recompute with the saved settings and region in a new folder.",
    },
    "replay_folder": {
        "zh": "选择重算结果父目录（将创建独立子目录）",
        "en": "Choose a parent folder for the new results folder",
    },
    "replay_complete": {
        "zh": "快照积分重算完成：{path}",
        "en": "Integration recomputed from snapshot: {path}",
    },
    "menu_export": {"zh": "导出结果...", "en": "Export Results..."},
    "quit": {"zh": "退出", "en": "Quit"},

    # 编辑菜单
    "undo": {"zh": "撤销", "en": "Undo"},
    "redo": {"zh": "重做", "en": "Redo"},
    "clear_noise": {"zh": "清除噪声区域", "en": "Clear Noise Regions"},
    "clear_schools": {"zh": "清除鱼群显示", "en": "Clear School Display"},

    # 显示菜单
    "reset_view": {"zh": "重置视图", "en": "Reset View"},
    "fit_view": {"zh": "适应窗口", "en": "Fit to Window"},
    "view_focus_echogram": {"zh": "专注声图", "en": "Focus Echogram"},
    "view_reset_layout": {"zh": "恢复默认布局", "en": "Restore Default Layout"},
    "dock_properties": {"zh": "处理与信息", "en": "Processing & Info"},
    "fileset_ctrl_title": {"zh": "文件与图层", "en": "Files & Layers"},
    "show_noise_overlay": {"zh": "显示噪声叠加", "en": "Show Noise Overlay"},
    "show_school_overlay": {"zh": "显示鱼群叠加", "en": "Show School Overlay"},
    "show_bottom_line": {"zh": "显示底线", "en": "Show Bottom Line"},

    # 处理菜单
    "run_all": {"zh": "全部运行", "en": "Run All"},
    "compute_sv": {"zh": "计算 Sv", "en": "Compute Sv"},
    "noise_removal": {"zh": "噪声去除", "en": "Noise Removal"},
    "detect_bottom": {"zh": "检测底部", "en": "Detect Bottom"},
    "detect_schools": {"zh": "检测鱼群", "en": "Detect Schools"},

    # 分析菜单
    "menu_export_schools": {"zh": "导出鱼群清单", "en": "Export School List"},

    # 帮助菜单
    "about": {"zh": "关于", "en": "About"},

    # ── 工具栏 ──
    "toolbar_import": {"zh": "导入数据", "en": "Import Data"},
    "toolbar_open_short": {"zh": "打开项目", "en": "Open"},
    "toolbar_open_project": {"zh": "打开项目", "en": "Open Project"},
    "toolbar_open_config": {"zh": "打开配置", "en": "Open Config"},
    "toolbar_save_config": {"zh": "保存配置", "en": "Save Config"},
    "toolbar_run_all": {"zh": "全部运行", "en": "Run All"},
    "toolbar_undo": {"zh": "撤销", "en": "Undo"},
    "toolbar_redo": {"zh": "重做", "en": "Redo"},
    "toolbar_export": {"zh": "导出", "en": "Export"},

    # Echogram 工具栏
    "toolbar_mode": {"zh": "模式", "en": "Mode"},
    "mode_navigate": {"zh": "导航", "en": "Navigate"},
    "mode_select_noise": {"zh": "选择噪声", "en": "Select Noise"},
    "mode_draw_bottom": {"zh": "绘制底线", "en": "Draw Bottom"},
    "mode_inspect": {"zh": "检查", "en": "Inspect"},
    "mode_pan": {"zh": "手爪平移", "en": "Pan"},
    "toolbar_reset": {"zh": "重置", "en": "Reset"},
    "toolbar_fit": {"zh": "适应", "en": "Fit"},
    "toolbar_prev": {"zh": "< 上一个", "en": "< Prev"},
    "toolbar_next": {"zh": "下一个 >", "en": "Next >"},
    "advanced_parameters": {"zh": "高级参数", "en": "Advanced Parameters"},
    "canvas_empty_title": {"zh": "声图工作区", "en": "Echogram Workspace"},
    "canvas_empty_hint": {
        "zh": "导入 RAW 数据或打开已有项目，开始查看和分析声图。",
        "en": "Import RAW data or open a project to view and analyze an echogram.",
    },
    "welcome_title": {"zh": "欢迎使用", "en": "Welcome"},
    "welcome_subtitle": {
        "zh": "导入声学数据或打开已有项目，开始分析。",
        "en": "Import acoustic data or open an existing project to begin.",
    },
    "welcome_recent": {"zh": "最近项目", "en": "Recent Projects"},
    "welcome_recent_empty": {"zh": "暂无最近项目", "en": "No recent projects"},
    "toolbar_color": {"zh": "颜色", "en": "Color"},
    "toolbar_sv": {"zh": "Sv", "en": "Sv"},
    "toolbar_sv_min": {"zh": "最小", "en": "Min"},
    "toolbar_sv_max": {"zh": "最大", "en": "Max"},

    # ── 状态栏 ──
    "status_ready": {"zh": "就绪 — 导入 Raw 文件开始", "en": "Ready — Import Raw files to start"},
    "status_depth": {"zh": "深度: -- m", "en": "Depth: -- m"},
    "status_depth_fmt": {"zh": "深度: {val:.1f} m", "en": "Depth: {val:.1f} m"},
    "status_sv": {"zh": "Sv: -- dB", "en": "Sv: -- dB"},
    "status_sv_fmt": {"zh": "Sv: {val:.1f} dB", "en": "Sv: {val:.1f} dB"},
    "status_zoom": {"zh": "缩放: 100%", "en": "Zoom: 100%"},
    "status_zoom_fmt": {"zh": "缩放: {val:.0%}", "en": "Zoom: {val:.0%}"},
    "status_coords": {"zh": "Ping: -- | 采样: --", "en": "Ping: -- | Sample: --"},
    "status_coords_fmt": {"zh": "Ping: {ping:.0f} | 采样: {sample:.0f}", "en": "Ping: {ping:.0f} | Sample: {sample:.0f}"},
    "status_gps": {"zh": "GPS: --", "en": "GPS: --"},

    # ── 左侧面板 ──
    "display_sv_raw": {"zh": "Sv (原始)", "en": "Sv (Raw)"},
    "display_sv_corrected": {"zh": "Sv (去噪)", "en": "Sv (Corrected)"},
    "panel_variables": {"zh": "变量列表", "en": "Variables"},

    # ── 右侧属性面板 ──
    "tab_file_info": {"zh": "文件信息", "en": "File Info"},
    "tab_processing": {"zh": "处理参数", "en": "Parameters"},
    "tab_statistics": {"zh": "统计结果", "en": "Statistics"},
    "panel_display_settings": {"zh": "显示设置", "en": "Display Settings"},
    "panel_annotations": {"zh": "标注与测量", "en": "Annotations & Measurements"},
    "panel_advanced_analysis": {"zh": "高级分析", "en": "Advanced Analysis"},
    "panel_export_hint": {
        "zh": "导出将使用当前 Echogram 与处理结果。",
        "en": "Export uses the current Echogram and processed results.",
    },
    "panel_annotation_tools_hint": {
        "zh": "选择、手爪平移和底线绘制工具位于上方工具栏。",
        "en": "Selection, hand panning, and bottom drawing tools are in the toolbar above.",
    },
    "panel_annotation_result_hint": {
        "zh": "检测结果会同步显示在下方区域浏览器。",
        "en": "Detection results are also shown in the region browser below.",
    },

    # 文件信息
    "info_sonar_model": {"zh": "声呐型号", "en": "Sonar Model"},
    "info_frequency": {"zh": "频率", "en": "Frequency"},
    "info_pings": {"zh": "Ping 数", "en": "Ping Count"},
    "info_samples": {"zh": "采样点数", "en": "Sample Count"},
    "info_time_range": {"zh": "时间范围", "en": "Time Range"},
    "info_no_data": {"zh": "--", "en": "--"},

    # 预设配置
    "preset_group": {"zh": "预设配置", "en": "Preset Config"},
    "preset_reservoir_name": {"zh": "水库调查", "en": "Reservoir Survey"},
    "preset_reservoir_description": {
        "zh": "适用于淡水水库的中小型鱼类调查",
        "en": "Small and medium-sized fish in freshwater reservoirs",
    },
    "preset_river_name": {"zh": "河流调查", "en": "River Survey"},
    "preset_river_description": {"zh": "适用于流动水体的鱼类调查", "en": "Fish in flowing waters"},
    "preset_ocean_name": {"zh": "海洋调查", "en": "Ocean Survey"},
    "preset_ocean_description": {
        "zh": "适用于海洋环境的大型鱼类和鱼群调查",
        "en": "Large fish and schools in marine environments",
    },
    "preset_default_name": {"zh": "默认配置", "en": "Default Config"},
    "preset_default_description": {"zh": "通用默认参数", "en": "General-purpose settings"},
    "preset_load": {"zh": "加载", "en": "Load"},
    "preset_save": {"zh": "保存", "en": "Save"},
    "preset_loaded": {"zh": "预设已加载", "en": "Preset Loaded"},
    "preset_loaded_msg": {"zh": "已加载预设: {name}", "en": "Loaded preset: {name}"},
    "preset_saved": {"zh": "保存成功", "en": "Saved"},
    "preset_saved_msg": {"zh": "当前配置已保存为自定义预设", "en": "Current config saved as custom preset"},

    # 噪声去除
    "noise_group": {"zh": "噪声去除", "en": "Noise Removal"},
    "noise_ping_num": {"zh": "Ping 数:", "en": "Ping Count:"},
    "noise_range_num": {"zh": "Range 样本:", "en": "Range Samples:"},
    "noise_snr_threshold": {"zh": "SNR 阈值:", "en": "SNR Threshold:"},
    "noise_policy_enabled": {"zh": "自动去噪", "en": "Automatic denoising"},
    "noise_policy_tip": {
        "zh": "重算积分时按当前设置先执行自动去噪；取消勾选后只应用人工噪声标注。",
        "en": "Apply automatic noise removal before recomputing. Manual noise masks still apply when disabled.",
    },

    # 表线设置
    "surface_group": {"zh": "表线设置", "en": "Surface Line"},
    "surface_depth": {"zh": "表线深度:", "en": "Surface Depth:"},

    # 底部检测
    "bottom_group": {"zh": "底部检测", "en": "Bottom Detection"},
    "bottom_method": {"zh": "检测方法:", "en": "Method:"},
    "bottom_sv_threshold": {"zh": "Sv 阈值:", "en": "Sv Threshold:"},
    "bottom_peak_threshold": {"zh": "峰值阈值:", "en": "Peak Threshold:"},
    "bottom_disc_threshold": {"zh": "判别阈值:", "en": "Discrimination Threshold:"},
    "bottom_sat_threshold": {"zh": "饱和阈值:", "en": "Saturation Threshold:"},
    "bottom_validation_window": {"zh": "验证窗口:", "en": "Validation Window:"},
    "bottom_validation_threshold": {"zh": "验证倍数:", "en": "Validation Factor:"},
    "bottom_smoothing_window": {"zh": "平滑窗口:", "en": "Smoothing Window:"},
    "bottom_search_min": {"zh": "最小深度:", "en": "Min Search Depth:"},
    "bottom_source": {"zh": "输入数据:", "en": "Input source:"},
    "bottom_source_corrected": {"zh": "去噪数据 (Sv_corrected)", "en": "Corrected (Sv_corrected)"},
    "bottom_source_raw": {"zh": "原始数据 (Sv)", "en": "Raw (Sv)"},
    "bottom_search_max": {"zh": "最大深度:", "en": "Max Search Depth:"},
    "bottom_search_max_auto": {"zh": "不限", "en": "Unlimited"},
    "bottom_offset_m": {"zh": "底部偏移:", "en": "Bottom offset:"},
    "bottom_max_slope": {"zh": "最大坡度:", "en": "Maximum slope:"},
    "bottom_min_echo_length": {"zh": "最小回波长度:", "en": "Minimum echo length:"},
    "bottom_second_echo_suppression": {"zh": "抑制二次回波", "en": "Suppress second echo"},
    "bottom_max_dropout_pings": {"zh": "最大连续缺测 Ping:", "en": "Max dropout pings:"},
    "bottom_bin_skip": {"zh": "跳过表层样本:", "en": "Skip surface samples:"},
    "bottom_window_len": {"zh": "平滑长度:", "en": "Window Length:"},
    "bottom_backstep": {"zh": "回步值:", "en": "Backstep:"},
    "btn_detect_bottom": {"zh": "检测底部", "en": "Detect"},
    "btn_draw_bottom": {"zh": "绘制底线", "en": "Draw"},
    "btn_update_bottom": {"zh": "更新底线", "en": "Update"},

    # 鱼群检测
    "school_group": {"zh": "鱼群检测", "en": "School Detection"},
    "school_method": {"zh": "检测方法:", "en": "Method:"},
    "school_sv_threshold": {"zh": "Sv 阈值:", "en": "Sv Threshold:"},
    "school_mincan": {"zh": "最小候选(深度/ping):", "en": "Min Candidate (Depth/Ping):"},
    "school_mincan_depth": {"zh": "最小候选 深度:", "en": "Min Candidate Depth:"},
    "school_mincan_ping": {"zh": "最小候选 Ping:", "en": "Min Candidate Ping:"},
    "school_maxlink": {"zh": "最大连接(深度/ping):", "en": "Max Link (Depth/Ping):"},
    "school_maxlink_depth": {"zh": "最大连接 深度:", "en": "Max Link Depth:"},
    "school_maxlink_ping": {"zh": "最大连接 Ping:", "en": "Max Link Ping:"},
    "school_minsho": {"zh": "最小鱼群(深度/ping):", "en": "Min School (Depth/Ping):"},
    "school_minsho_depth": {"zh": "最小鱼群 深度:", "en": "Min School Depth:"},
    "school_minsho_ping": {"zh": "最小鱼群 Ping:", "en": "Min School Ping:"},
    "school_min_threshold": {"zh": "最小阈值:", "en": "Min Threshold:"},
    "school_max_depth_dist": {"zh": "最大深度间隔:", "en": "Max Depth Distance:"},
    "school_max_ping_dist": {"zh": "最大水平间隔:", "en": "Max Ping Distance:"},
    "school_max_time_gap": {"zh": "最大时间间隔:", "en": "Max Time Gap:"},
    "school_min_shoal_pings": {"zh": "最小鱼群 Ping 数:", "en": "Min Shoal Pings:"},
    "school_min_shoal_height": {"zh": "最小鱼群高度:", "en": "Min Shoal Height:"},
    "btn_detect_schools": {"zh": "检测鱼群", "en": "Detect Schools"},

    # 网格分析
    "btn_statistics": {"zh": "统计结果", "en": "Statistics"},

    # 其他功能按钮
    "btn_quality_check": {"zh": "数据质量检查", "en": "Quality Check"},
    "btn_multifreq": {"zh": "多频分析", "en": "Multi-Freq Analysis"},
    "btn_sv_stats": {"zh": "Sv 统计摘要", "en": "Sv Statistics"},
    "btn_transect_split": {"zh": "Transect 分段", "en": "Transect Split"},
    "btn_apply_all": {"zh": "应用全部参数", "en": "Apply All Parameters"},
    "btn_apply_current_layer": {"zh": "应用到当前 Layer", "en": "Apply to Current Layer"},
    "tab_echo_integration": {"zh": "回声积分", "en": "Echo Integration"},
    "tab_lines": {"zh": "线段", "en": "Lines"},
    "grid_opacity": {"zh": "网格不透明度", "en": "Grid opacity"},
    "grid_percent": {"zh": "{value}%", "en": "{value}%"},
    "show_grid_labels": {"zh": "显示网格数值", "en": "Show grid values"},
    "bottom_width": {"zh": "底线宽度", "en": "Bottom width"},
    "surface_width": {"zh": "表线宽度", "en": "Surface width"},
    "width_unit": {"zh": " px", "en": " px"},
    "reset_display": {"zh": "恢复默认显示样式", "en": "Reset Display Defaults"},
    "reset_display_hint": {
        "zh": "仅恢复网格不透明度、数值标签和线宽。保留色图、声强范围和网格开关。",
        "en": "Reset grid opacity, value labels and line widths. Keep the color map, dB range and grid visibility.",
    },
    "show_grid_overlay": {"zh": "显示积分网格", "en": "Show Integration Grid"},
    "grid_overlay_hint": {
        "zh": "积分完成后在声图叠加 ESU 单元（按 mean_Sv 着色）",
        "en": "Overlay ESU cells on the echogram after integration (colored by mean_Sv)",
    },
    "channel_combo_tip": {
        "zh": "当前显示/处理所用声学通道（多通道分析仍以实现为准）",
        "en": "Acoustic channel for display/processing context",
    },
    "integration_empty_hint": {
        "zh": "尚无积分结果。在本页设置参数后点击「回声积分」。",
        "en": "No integration results yet. Set parameters and run Echo Integration.",
    },
    "integration_empty_short": {"zh": "暂无积分结果", "en": "No integration results"},
    "integration_view_results": {"zh": "查看结果", "en": "View Results"},
    "schools_empty_hint": {"zh": "暂无鱼群检测结果", "en": "No school detection results"},
    "integration_summary": {
        "zh": "积分结果 {n} 行（预览最多 200 行）",
        "en": "{n} integration rows (preview up to 200)",
    },

    # ── 回声积分 ──
    "menu_integration": {"zh": "回声积分", "en": "Echo Integration"},
    "integration_group": {"zh": "回声积分", "en": "Echo Integration"},
    "integration_esu_type": {"zh": "ESU 类型:", "en": "ESU Type:"},
    "integration_esu_pings": {"zh": "Ping 数", "en": "Pings"},
    "integration_esu_distance": {"zh": "GPS 距离 (m)", "en": "GPS Distance (m)"},
    "integration_esu_size": {"zh": "ESU 大小:", "en": "ESU Size:"},
    "integration_ts_default": {"zh": "TS 默认值:", "en": "TS Default:"},
    "integration_layer_width": {"zh": "垂直层宽:", "en": "Layer Width:"},
    "integration_min_threshold": {"zh": "最小 Sv 阈值:", "en": "Min Sv Threshold:"},
    "integration_max_threshold": {"zh": "最大 Sv 阈值:", "en": "Max Sv Threshold:"},
    "integration_abc": {"zh": "ABC", "en": "ABC"},
    "integration_density": {"zh": "密度", "en": "Density"},
    "btn_integration": {"zh": "回声积分", "en": "Echo Integration"},
    "msg_integration_running": {"zh": "回声积分中...", "en": "Echo integration..."},
    "msg_integration_done": {"zh": "回声积分完成: {n} 个单元", "en": "Echo integration done: {n} cells"},
    "stats_tab_integration": {"zh": "回声积分", "en": "Echo Integration"},
    "integration_info": {"zh": "回声积分: --", "en": "Integration: --"},
    "integration_info_fmt": {"zh": "回声积分: {n} 个单元", "en": "Integration: {n} cells"},
    "integration_headers": {
        "zh": ["ESU", "Ping 范围", "深度范围", "平均 Sv", "ABC", "最小 Sv", "最大 Sv", "有效样本", "密度(ind/ha)"],
        "en": ["ESU", "Ping Range", "Depth Range", "Mean Sv", "ABC", "Min Sv", "Max Sv", "Good Samples", "Density (ind/ha)"],
    },
    "stats_no_integration_data": {"zh": "没有回声积分数据可导出", "en": "No integration data to export"},

    # ── 单体目标检测 ──
    "single_target_real_group": {"zh": "真实 SED（分裂波束）", "en": "Real SED (Split-beam)"},
    "st_real_ts_threshold": {"zh": "TS 阈值:", "en": "TS Threshold:"},
    "st_real_pldl": {"zh": "脉冲判定电平:", "en": "Pulse Length Level:"},
    "st_real_min_norm_pulse": {"zh": "最小归一化脉宽:", "en": "Min Norm Pulse:"},
    "st_real_max_norm_pulse": {"zh": "最大归一化脉宽:", "en": "Max Norm Pulse:"},
    "st_real_max_angle_std": {"zh": "最大角度标准差:", "en": "Max Angle Std Dev:"},
    "st_real_max_beam_comp": {"zh": "最大波束补偿:", "en": "Max Beam Comp:"},
    "st_real_min_depth": {"zh": "最小深度:", "en": "Min Depth:"},
    "st_real_max_depth": {"zh": "最大深度:", "en": "Max Depth:"},
    "btn_real_sed": {"zh": "真实 SED 检测", "en": "Real SED Detection"},
    "msg_real_sed_running": {"zh": "正在运行真实 SED...", "en": "Running real SED..."},
    "msg_real_sed_done": {"zh": "真实 SED 完成: {n} 个目标", "en": "Real SED done: {n} targets"},
    "msg_real_sed_none": {"zh": "未检测到单体目标\n尝试降低 TS 阈值", "en": "No single targets detected\nTry lowering TS threshold"},
    "stats_tab_real_sed": {"zh": "真实 SED", "en": "Real SED"},
    "real_sed_info": {"zh": "SED 网格聚合: --", "en": "SED Grid Aggregation: --"},
    "real_sed_info_fmt": {"zh": "SED 网格聚合: {n} 个网格含目标", "en": "SED Grid: {n} cells with targets"},
    "real_sed_headers": {
        "zh": ["ESU", "Ping 范围", "深度范围", "目标数", "TS 均值", "TS 标准差", "TS 最小", "TS 最大", "经度", "纬度"],
        "en": ["ESU", "Ping Range", "Depth Range", "Targets", "TS Mean", "TS Std", "TS Min", "TS Max", "Lon", "Lat"],
    },
    "stats_no_real_sed_data": {"zh": "没有真实 SED 数据可导出", "en": "No real SED data to export"},

    # ── 底部区域表格 ──
    "region_headers": {
        "zh": ["ID", "名称", "类型", "Ping 范围", "深度范围", "面积", "平均 Sv"],
        "en": ["ID", "Name", "Type", "Ping Range", "Depth Range", "Area", "Mean Sv"],
    },
    "region_school": {"zh": "鱼群", "en": "School"},
    "region_noise": {"zh": "噪声", "en": "Noise"},
    "region_inspect": {"zh": "检查", "en": "Inspect"},
    "region_delete": {"zh": "删除区域", "en": "Delete Region"},
    "region_export_data": {"zh": "导出区域数据", "en": "Export Region Data"},
    "region_prev": {"zh": "上一条", "en": "Prev"},
    "region_next": {"zh": "下一条", "en": "Next"},
    "bottom_region_tab": {"zh": "区域", "en": "Regions"},
    "bottom_messages_tab": {"zh": "消息", "en": "Messages"},
    "messages_clear": {"zh": "清空", "en": "Clear"},
    "view_tab": {"zh": "声图 {n}", "en": "Echogram {n}"},
    "status_time": {"zh": "时间: --", "en": "Time: --"},
    "status_time_fmt": {"zh": "时间: {t}", "en": "Time: {t}"},

    # ── 统计对话框 ──
    "stats_title": {"zh": "统计结果", "en": "Statistics"},
    "stats_tab_summary": {"zh": "鱼群", "en": "Schools"},
    "stats_school_list": {"zh": "鱼群列表", "en": "School List"},
    "stats_filter": {"zh": "过滤:", "en": "Filter:"},
    "stats_filter_placeholder": {"zh": "输入过滤文本...", "en": "Enter filter text..."},
    "stats_refresh": {"zh": "刷新", "en": "Refresh"},
    "stats_copy_selected": {"zh": "复制选中行", "en": "Copy Selected"},
    "stats_copy_all": {"zh": "复制全部", "en": "Copy All"},
    "stats_export_selected": {"zh": "导出选中行", "en": "Export Selected"},
    "stats_btn_export": {"zh": "导出数据", "en": "Export Data"},
    "stats_btn_export_all": {"zh": "导出全部", "en": "Export All"},
    "stats_btn_copy": {"zh": "复制到剪贴板", "en": "Copy to Clipboard"},
    "stats_copy_success": {"zh": "复制成功", "en": "Copied"},
    "stats_copy_msg": {"zh": "已复制 {n} 行数据到剪贴板", "en": "Copied {n} rows to clipboard"},
    "stats_export_success": {"zh": "导出成功", "en": "Export Success"},
    "stats_export_failed": {"zh": "导出失败", "en": "Export Failed"},
    "stats_no_data_export": {"zh": "没有数据可导出", "en": "No data to export"},
    "stats_no_data_warn": {"zh": "没有 {name} 数据可导出", "en": "No {name} data to export"},
    "stats_select_rows_warn": {"zh": "请先选择要导出的行", "en": "Please select rows to export first"},
    "stats_no_school_data": {"zh": "没有鱼群数据可导出", "en": "No school data to export"},

    # 网格统计表头
    # 鱼群统计表头
    "school_headers": {
        "zh": ["ID", "Ping 范围", "深度范围", "面积", "平均 Sv", "中心深度"],
        "en": ["ID", "Ping Range", "Depth Range", "Area", "Mean Sv", "Centroid Depth"],
    },

    # ── 导出对话框 ──
    "export_title": {"zh": "导出设置", "en": "Export Settings"},
    "export_format_group": {"zh": "导出格式", "en": "Export Format"},
    "export_netcdf": {"zh": "netCDF (.nc) — 推荐大数据集", "en": "netCDF (.nc) — Recommended for large datasets"},
    "export_csv": {"zh": "CSV (.csv) — 通用格式", "en": "CSV (.csv) — Universal format"},
    "export_excel": {"zh": "Excel (.xlsx) — 多 sheet", "en": "Excel (.xlsx) — Multi-sheet"},
    "export_zarr": {"zh": "Zarr (.zarr) — 云优化", "en": "Zarr (.zarr) — Cloud optimized"},
    "export_content_group": {"zh": "导出内容", "en": "Export Content"},
    "export_sv_data": {"zh": "Sv 数据", "en": "Sv Data"},
    "export_school_list": {"zh": "鱼群清单", "en": "School List"},
    "export_grid_stats": {"zh": "网格统计", "en": "Grid Statistics"},
    "export_cancel": {"zh": "取消", "en": "Cancel"},
    "export_confirm": {"zh": "导出", "en": "Export"},

    # ── 质量检查对话框 ──
    "quality_title": {"zh": "数据质量检查", "en": "Data Quality Check"},
    "quality_waiting": {"zh": "等待检查...", "en": "Waiting..."},
    "quality_sv_group": {"zh": "Sv 数据质量", "en": "Sv Data Quality"},
    "quality_sv_range": {"zh": "Sv 值范围:", "en": "Sv Range:"},
    "quality_data_size": {"zh": "数据尺寸:", "en": "Data Size:"},
    "quality_nan_ratio": {"zh": "NaN 比例:", "en": "NaN Ratio:"},
    "quality_bottom_group": {"zh": "底线质量", "en": "Bottom Line Quality"},
    "quality_valid_pings": {"zh": "有效 Ping 数:", "en": "Valid Pings:"},
    "quality_warnings": {"zh": "警告列表", "en": "Warnings"},
    "quality_no_warnings": {"zh": "所有检查通过，无警告", "en": "All checks passed, no warnings"},
    "quality_close": {"zh": "关闭", "en": "Close"},
    "quality_failed": {"zh": "✕ 检查失败", "en": "✕ Check Failed"},
    "quality_warn": {"zh": "⚠ 存在警告", "en": "⚠ Warnings Found"},
    "quality_passed": {"zh": "✓ 检查通过", "en": "✓ Check Passed"},

    # ── 多频分析对话框 ──
    "multifreq_title": {"zh": "多频率分析", "en": "Multi-Frequency Analysis"},
    "multifreq_tab_summary": {"zh": "通道摘要", "en": "Channel Summary"},
    "multifreq_tab_compare": {"zh": "频率对比", "en": "Frequency Comparison"},
    "multifreq_summary_group": {"zh": "通道摘要", "en": "Channel Summary"},
    "multifreq_compare_group": {"zh": "多频率 ABC 对比", "en": "Multi-Frequency ABC Comparison"},
    "multifreq_need_2channels": {"zh": "需要至少 2 个通道才能进行频率对比", "en": "At least 2 channels required for comparison"},
    "multifreq_summary_headers": {
        "zh": ["通道", "频率 (Hz)", "Ping 数", "采样点数"],
        "en": ["Channel", "Frequency (Hz)", "Pings", "Samples"],
    },
    "multifreq_compare_headers": {
        "zh": ["通道", "频率 (Hz)", "平均 ABC", "标准差 ABC", "最大 ABC"],
        "en": ["Channel", "Frequency (Hz)", "Mean ABC", "Std ABC", "Max ABC"],
    },
    "multifreq_btn_csv": {"zh": "导出 CSV", "en": "Export CSV"},
    "multifreq_btn_all": {"zh": "导出全部", "en": "Export All"},
    "multifreq_btn_copy": {"zh": "复制到剪贴板", "en": "Copy to Clipboard"},

    # ── 对话框通用 ──
    "dialog_warning": {"zh": "警告", "en": "Warning"},
    "dialog_error": {"zh": "错误", "en": "Error"},
    "dialog_info": {"zh": "提示", "en": "Info"},
    "dialog_success": {"zh": "成功", "en": "Success"},
    "dialog_input_error": {"zh": "输入错误", "en": "Input Error"},
    "dialog_processing_error": {"zh": "处理错误", "en": "Processing Error"},
    "unsaved_changes_title": {"zh": "未保存的项目", "en": "Unsaved Project"},
    "unsaved_changes_prompt": {
        "zh": "当前项目有未保存的分析修改。是否保存？",
        "en": "The current project has unsaved analysis changes. Save them?",
    },
    "export_overwrite_title": {"zh": "确认覆盖导出文件", "en": "Confirm Export Overwrite"},
    "export_overwrite_prompt": {
        "zh": "以下导出目标已存在：\n{paths}\n\n确认覆盖全部目标吗？",
        "en": "The following export targets already exist:\n{paths}\n\nOverwrite all targets?",
    },
    "msg_export_cancelled": {"zh": "导出已取消，未写入文件", "en": "Export cancelled; no files were written"},
    "msg_export_zarr_exists": {
        "zh": "Zarr 目标已存在，为保护已有数据，本批导出已取消：\n{paths}",
        "en": "Existing Zarr targets are protected; this batch was cancelled:\n{paths}",
    },

    # ── 主窗口消息 ──
    "msg_load_file_first": {"zh": "请先加载文件", "en": "Please load a file first"},
    "msg_load_data_first": {"zh": "请先加载数据", "en": "Please load data first"},
    "msg_loading_files": {"zh": "加载 {n} 个文件...", "en": "Loading {n} files..."},
    "msg_loading_file": {"zh": "[{cur}/{total}] 加载 {name}...", "en": "[{cur}/{total}] Loading {name}..."},
    "msg_merging_files": {"zh": "合并 {n} 个文件...", "en": "Merging {n} files..."},
    "msg_files_merged": {"zh": "文件合并完成: {n} pings", "en": "Files merged: {n} pings"},
    "msg_no_project": {"zh": "当前没有项目可保存（请先新建项目）", "en": "No project to save (create a new project first)"},
    "msg_project_saved": {"zh": "项目已保存: {path}", "en": "Project saved: {path}"},
    "msg_project_opened": {"zh": "项目已打开: {name}", "en": "Project opened: {name}"},
    "msg_close_pending": {
        "zh": "后台任务结束后将自动关闭",
        "en": "This window will close when the task finishes.",
    },
    "msg_processing_busy": {
        "zh": "请等待当前后台任务完成后再执行新的数据处理",
        "en": "Wait for the current task to finish before starting another.",
    },
    "msg_save_busy": {
        "zh": "请等待当前处理完成后保存快照",
        "en": "Wait for processing to finish before saving a snapshot.",
    },
    "msg_recompute": {"zh": "参数已变更：{items}结果需要重新计算", "en": "Settings changed. Recompute: {items}"},
    "msg_export_incomplete": {
        "zh": "当前项目包含未确认接受的 RAW 文件失败，分析成果不能正式导出。",
        "en": "Confirm the subset of RAW files loaded successfully before exporting results.",
    },
    "msg_export_stale": {
        "zh": "以下结果已过期或不完整，请重算后再导出：{items}",
        "en": "Recompute these outdated or incomplete results before export: {items}",
    },
    "msg_missing_channel": {
        "zh": "数据中不存在声学通道：{channel}",
        "en": "Acoustic channel not found: {channel}",
    },
    "msg_raw_partial": {
        "zh": "部分 raw 文件处理失败，已继续合并成功文件：\n{details}",
        "en": "Some RAW files failed. The remaining files were merged.\n{details}",
    },
    "msg_accept_subset": {
        "zh": "部分 RAW 文件处理失败。是否明确接受成功文件作为本次调查的完整输入范围？",
        "en": "Some RAW files failed. Use the successfully loaded files as the entire survey?",
    },
    "msg_subset_accepted": {
        "zh": "已确认以成功加载的 RAW 子集作为本次完整分析范围",
        "en": "The loaded RAW files now define the entire survey.",
    },
    "msg_merge_details": {
        "zh": "文件合并完成：{n} pings；重复 ping 去重 {duplicates} 个；时间断档后 ping：{gaps}",
        "en": "Merged {n} pings. Duplicates removed: {duplicates}. Pings after time gaps: {gaps}",
    },
    "msg_bottom_bad_length": {
        "zh": "底线检测结果长度异常：得到 {actual} 个点，期望 {expected} 个点",
        "en": "Bottom detection returned {actual} points. Expected {expected}.",
    },
    "msg_bottom_empty": {
        "zh": "底线检测完成，但结果全部为空：有效点 0/{total}",
        "en": "Bottom detection found no valid points (0/{total}).",
    },
    "msg_region_excluded": {
        "zh": "分析区域排除 {n} 个边界缺失、交叉或越界的 ping",
        "en": "Excluded {n} pings with missing, crossed or out-of-range boundaries.",
    },
    "msg_noise_unconfirmed": {
        "zh": "当前项目的自动去噪策略尚未确认，请先在处理面板明确选择后再重算。",
        "en": "Choose an automatic denoising policy in the processing panel before recomputing.",
    },
    "msg_sed_cancelled": {"zh": "SED 已取消", "en": "SED cancelled"},
    "msg_sed_file_failed": {
        "zh": "SED 文件失败: {path} ({stage})",
        "en": "SED failed for {path} ({stage})",
    },
    "msg_sed_failure": {
        "zh": "SED 文件失败: {path} [{stage}]: {error}",
        "en": "SED failed for {path} [{stage}]: {error}",
    },
    "msg_sed_all_failed": {
        "zh": "所有 raw 文件的 SED 均处理失败\n{details}",
        "en": "SED failed for all RAW files\n{details}",
    },
    "stats_unknown_channel": {"zh": "未记录通道", "en": "Unknown channel"},
    "stats_stale_channel": {
        "zh": "历史/过期结果 · 通道 {channel}",
        "en": "Historical or stale results · Channel {channel}",
    },
    "msg_project_busy": {
        "zh": "请等待当前后台任务完成后再切换项目",
        "en": "Wait for the current task to finish before switching projects.",
    },
    "raw_locate_title": {"zh": "定位 RAW 文件", "en": "Locate RAW files"},
    "raw_locate_button": {"zh": "选择文件夹…", "en": "Locate folder…"},
    "raw_locate_prompt": {
        "zh": "缺少 {n} 个 RAW 文件。请选择录音所在文件夹或其上一级目录。",
        "en": "{n} RAW file(s) missing. Select the recording folder or its parent.",
    },
    "raw_locate_retry": {
        "zh": "在 {folder} 中仍未找到以下 {n} 个 RAW 文件。请选择其他文件夹或取消。",
        "en": "{n} RAW file(s) still missing in {folder}. Choose another folder or cancel.",
    },
    "msg_verify_project": {"zh": "正在校验 RAW 文件…", "en": "Verifying RAW files…"},
    "msg_verifying_raw": {
        "zh": "[{cur}/{total}] 校验 {name}",
        "en": "[{cur}/{total}] Verifying {name}",
    },
    "msg_verify_raw_failed": {
        "zh": "RAW 校验失败，请检查读取权限后重试。{reason}",
        "en": "RAW verification failed. Check read access and retry. {reason}",
    },
    "msg_raw_loaded": {"zh": "[{cur}/{total}] 已加载 {name}", "en": "[{cur}/{total}] Loaded {name}"},
    "msg_raw_failed": {
        "zh": "[{cur}/{total}] 加载失败 {name}",
        "en": "[{cur}/{total}] Failed to load {name}",
    },
    "msg_raw_all_failed": {
        "zh": "全部 RAW 加载失败，请检查录音和校准配置。详见消息面板。",
        "en": "No RAW files loaded. Check recordings and calibration. See Messages.",
    },
    "msg_project_load_failed": {
        "zh": "无法打开项目 {path}\n{reason}\n请检查项目文件和读取权限。",
        "en": "Cannot open project {path}\n{reason}\nCheck the project file and read access.",
    },
    "msg_project_raw_missing": {
        "zh": "缺少 {n} 个 RAW 文件，请重新连接磁盘或重新打开项目定位文件。\n{files}",
        "en": "{n} RAW file(s) missing. Reconnect the drive or reopen to locate them.\n{files}",
    },
    "msg_project_raw_mismatch": {
        "zh": "{n} 个 RAW 文件的 MD5 校验和不匹配。请恢复原始录音后重试，或用新录音新建项目。\n{files}",
        "en": "RAW checksum mismatch (MD5) for {n} file(s). Restore the original recordings "
              "or start a new project with these files.\n{files}",
    },
    "msg_project_partial": {
        "zh": "部分 RAW 加载失败，已保留当前项目。请在消息面板检查文件和校准错误。",
        "en": "Some RAW files failed. Project unchanged. Check files and calibration in Messages.",
    },
    "msg_project_channel_missing": {
        "zh": "项目未切换。校准数据缺少通道 {channel}，请核对原始录音和通道设置。",
        "en": "Project unchanged. Missing channel {channel}. Check recordings and settings.",
    },
    "msg_project_mask_mismatch": {
        "zh": "项目未切换。掩膜尺寸与数据不符，请核对 RAW 文件和合并网格后重新导入。",
        "en": "Project unchanged. Mask size differs. Check RAW files and merge grid.",
    },
    "msg_project_noise_policy": {
        "zh": "旧项目未记录去噪策略。请在重算设置中选择去噪策略后再重算。",
        "en": "Legacy project. Select a noise removal policy before replay.",
    },
    "msg_project_stale": {
        "zh": "历史结果待核验，请在导出前重算。",
        "en": "Historical results. Recompute before export.",
    },
    "msg_channel_stale": {
        "zh": "通道 {channel} 的结果待重算，请重算后再导出。",
        "en": "Channel {channel} has stale results. Recompute before export.",
    },
    "msg_channel_active": {"zh": "当前通道 {channel}", "en": "Active channel {channel}"},
    "msg_project_relocated": {
        "zh": "已重新定位 {n} 个 RAW 文件，请保存 .ep 项目。",
        "en": "Relocated {n} RAW file(s). Save the .ep project.",
    },
    "msg_import_first": {"zh": "请先导入文件", "en": "Please import files first"},
    "msg_detect_schools_first": {"zh": "请先检测鱼群", "en": "Please detect schools first"},
    "msg_bottom_manually_edited": {"zh": "底线已手动编辑，跳过自动检测", "en": "Bottom manually edited, skipping auto-detect"},
    "msg_surface_depth": {"zh": "表线深度: {val:.1f} m", "en": "Surface depth: {val:.1f} m"},
    "msg_mode": {"zh": "模式: {mode}", "en": "Mode: {mode}"},
    "msg_bottom_updated": {"zh": "底线已更新并保存", "en": "Bottom line updated and saved"},
    "msg_bottom_line_updated": {"zh": "底线已手动更新", "en": "Bottom line manually updated"},
    "msg_draw_bottom_mode": {"zh": "绘制底线模式：左键拖动绘制，右键完成", "en": "Draw bottom: left-drag to draw, right-click to finish"},
    "msg_analysis_region_on": {"zh": "分析区域限定已开启", "en": "Analysis region enabled"},
    "msg_analysis_region_off": {"zh": "分析区域限定已关闭", "en": "Analysis region disabled"},
    "msg_noise_cleared": {"zh": "已清除噪声区域", "en": "Noise regions cleared"},
    "msg_schools_cleared": {"zh": "已清除鱼群显示", "en": "School display cleared"},
    "msg_sv_computed": {"zh": "Sv 计算完成", "en": "Sv computed"},
    "msg_noise_removed": {"zh": "噪声去除完成（显示去噪数据，原始 Sv 已保留）", "en": "Noise removed (showing corrected, original Sv preserved)"},
    "msg_bottom_detected": {"zh": "底部检测完成 — 分析区域已启用，已进入绘制底线模式", "en": "Bottom detected — analysis region enabled, entered draw-bottom mode"},
    "msg_schools_detected": {"zh": "鱼群检测完成: {n} 个鱼群像素", "en": "School detection done: {n} pixels"},
    "msg_export_done": {"zh": "导出完成: {n} 个文件 → {dir}", "en": "Export done: {n} files → {dir}"},
    "msg_export_failed": {"zh": "导出失败：\n{errors}", "en": "Export failed:\n{errors}"},
    "msg_export_partial": {
        "zh": "部分文件导出失败（成功 {ok} 个，失败 {fail} 个）：\n{errors}",
        "en": "Export completed with errors ({ok} succeeded, {fail} failed):\n{errors}",
    },
    "msg_config_loaded": {"zh": "配置已加载: {path}", "en": "Config loaded: {path}"},
    "msg_config_saved": {"zh": "配置已保存: {path}", "en": "Config saved: {path}"},
    "msg_no_config": {"zh": "无配置可保存", "en": "No config to save"},
    "msg_params_applied": {"zh": "参数已应用，开始处理...", "en": "Parameters applied, processing..."},
    "msg_processing": {"zh": "处理中...", "en": "Processing..."},
    "msg_channel_info": {"zh": "通道信息", "en": "Channel Info"},
    "msg_freq_comparison": {"zh": "频率对比 (ABC)", "en": "Frequency Comparison (ABC)"},
    "msg_ts_stats": {"zh": "TS 统计", "en": "TS Statistics"},
    "msg_mean": {"zh": "均值", "en": "Mean"},
    "msg_median": {"zh": "中位", "en": "Median"},
    "msg_range": {"zh": "范围", "en": "Range"},
    "msg_target_columns": {"zh": "目标列", "en": "Target Columns"},
    "msg_p5_p95": {"zh": "P5~P95", "en": "P5~P95"},
    "msg_computing_sv": {"zh": "计算 Sv...", "en": "Computing Sv..."},
    "msg_removing_noise": {"zh": "去除噪声...", "en": "Removing noise..."},
    "msg_detecting_bottom": {"zh": "检测底部...", "en": "Detecting bottom..."},
    "msg_bottom_detection": {"zh": "检测底部 (方法: {method})...", "en": "Detecting bottom (method: {method})..."},
    "msg_detecting_schools": {"zh": "检测鱼群...", "en": "Detecting schools..."},
    "msg_quality_checking": {"zh": "正在检查数据质量...", "en": "Checking data quality..."},
    "msg_multifreq_analyzing": {"zh": "正在分析多频率通道...", "en": "Analyzing multi-frequency channels..."},
    "msg_sv_stats": {"zh": "计算 Sv 统计...", "en": "Computing Sv statistics..."},
    "msg_transect_split": {"zh": "分段中...", "en": "Splitting transects..."},
    "msg_no_sv_stats": {"zh": "无统计结果", "en": "No statistics available"},
    "msg_sv_stats_title": {"zh": "Sv 统计摘要", "en": "Sv Statistics Summary"},
    "msg_transect_split_done": {"zh": "分段完成：共 {n} 个 transect", "en": "Split done: {n} transects"},
    "msg_multifreq_title": {"zh": "多频率分析", "en": "Multi-Frequency Analysis"},
    "msg_multifreq_channels": {"zh": "通道数: {n}", "en": "Channels: {n}"},

    # ── 质量检查弹窗 ──
    "quality_report_title_pass": {"zh": "质量检查通过 ✓", "en": "Quality Check Passed ✓"},
    "quality_report_title_fail": {"zh": "质量检查发现问题 ⚠", "en": "Quality Issues Found ⚠"},
    "quality_report_sv_data": {"zh": "Sv 数据: {pings} pings × {samples} samples", "en": "Sv Data: {pings} pings × {samples} samples"},
    "quality_report_sv_range": {"zh": "Sv 范围: [{min:.1f}, {max:.1f}] dB", "en": "Sv Range: [{min:.1f}, {max:.1f}] dB"},
    "quality_report_nan": {"zh": "NaN 比例: {ratio:.1%}", "en": "NaN Ratio: {ratio:.1%}"},
    "quality_report_bottom": {"zh": "底线: {n} 个有效 ping", "en": "Bottom: {n} valid pings"},

    # ── 网格分析错误 ──

    # ── 管线步骤名 ──
    "pipeline_complete": {"zh": "处理流程已完成", "en": "Processing complete"},
    "pipeline_sv": {"zh": "计算 Sv", "en": "Compute Sv"},
    "pipeline_noise": {"zh": "噪声去除", "en": "Noise Removal"},
    "pipeline_bottom": {"zh": "底部检测", "en": "Bottom Detection"},
    "pipeline_schools": {"zh": "鱼群检测", "en": "School Detection"},

    # ── 右键菜单消息 ──
    "msg_no_loaded_files": {"zh": "没有已加载的文件，请先导入", "en": "No loaded files, please import first"},
    "msg_boundary_reached": {"zh": "已到达边界 (文件 {cur}/{total})", "en": "At boundary (file {cur}/{total})"},
    "msg_batch_in_progress": {"zh": "批量处理正在进行中", "en": "Batch processing in progress"},
    "msg_frequency": {"zh": "频率: {ch}", "en": "Frequency: {ch}"},
    "msg_region_sv_avg": {"zh": "区域 Sv 平均值: {val:.1f} dB", "en": "Region mean Sv: {val:.1f} dB"},

    # ── 质量警告 ──
    "quality_sv_all_nan": {"zh": "Sv 全部为 NaN，无有效数据", "en": "All Sv values are NaN, no valid data"},
    "quality_sv_range_warn": {"zh": "Sv 最小值 {val:.1f} dB 异常偏小（<-120 dB）", "en": "Sv min {val:.1f} dB abnormally low (<-120 dB)"},
    "quality_sv_range_high": {"zh": "Sv 最大值 {val:.1f} dB 异常偏大（>10 dB）", "en": "Sv max {val:.1f} dB abnormally high (>10 dB)"},
    "quality_nan_critical": {"zh": "[严重] NaN 比例 {ratio:.1%} 过高（>98%，数据几乎全空）", "en": "[CRITICAL] NaN ratio {ratio:.1%} too high (>98%, nearly empty)"},
    "quality_nan_warning": {"zh": "[警告] NaN 比例 {ratio:.1%} 偏高（>90%，大部分数据缺失）", "en": "[WARNING] NaN ratio {ratio:.1%} high (>90%, most data missing)"},
    "quality_nan_info": {"zh": "[提示] NaN 比例 {ratio:.1%} 较高（>80%），统计结果可能不稳定", "en": "[INFO] NaN ratio {ratio:.1%} elevated (>80%), stats may be unstable"},
    "quality_pings_low": {"zh": "Ping 数过少（{n}），统计结果可能不可靠", "en": "Too few pings ({n}), results may be unreliable"},
    "quality_bottom_all_nan": {"zh": "底线全部为 NaN，无法检测底部", "en": "All bottom values are NaN"},
    "quality_bottom_negative": {"zh": "底线异常负值: {val:.2f}", "en": "Abnormal negative bottom: {val:.2f}"},
    "quality_bottom_exceed": {"zh": "底线超出采样范围", "en": "Bottom exceeds sample range"},
    "quality_bottom_jump": {"zh": "底线跳变过大（最大 {val:.0f} samples）", "en": "Bottom jump too large (max {val:.0f} samples)"},
    "quality_bottom_nan_high": {"zh": "底线 NaN 比例 {ratio:.1%} 过高（>30%）", "en": "Bottom NaN ratio {ratio:.1%} too high (>30%)"},

    # ── 语言切换 ──
    "menu_language": {"zh": "语言(&L)", "en": "&Language"},
    "lang_zh": {"zh": "中文", "en": "Chinese"},
    "lang_en": {"zh": "English", "en": "English"},
    "lang_switch_prompt": {
        "zh": "语言已切换为中文，重启应用后生效",
        "en": "Language switched to English, restart to apply",
    },

    # 昼光工作台
    "edit_line": {"zh": "编辑线段", "en": "Edit line"},
    "draw_line": {"zh": "绘制线段", "en": "Draw line"},
    "toolbar_display_sv": {"zh": "显示 / Sv", "en": "Display / Sv"},
    "toolbar_display_summary_fmt": {"zh": "{cmap} · {vmin}~{vmax} dB", "en": "{cmap} · {vmin}~{vmax} dB"},
    "toolbar_reset_range": {"zh": "重置范围 (-70 ~ -20 dB)", "en": "Reset Range (-70 ~ -20 dB)"},
    "toolbar_panels": {"zh": "面板", "en": "Panels"},
    "tooltip_shortcut_fmt": {"zh": "{text} ({shortcut})", "en": "{text} ({shortcut})"},
    "toolbar_import_raw": {"zh": "导入 Raw", "en": "Import Raw"},
    "toolbar_open_stats": {"zh": "打开详细统计表", "en": "Open Detailed Statistics"},
    "step_sv": {"zh": "Sv 校准", "en": "Sv Calibration"},
    "step_noise": {"zh": "背景去噪", "en": "Background Noise"},
    "step_bottom": {"zh": "底线锁定", "en": "Bottom Lock"},
    "step_schools": {"zh": "鱼群识别", "en": "School Detection"},
    "step_integration": {"zh": "回声积分", "en": "Echo Integration"},
    "step_analysis_region_fmt": {"zh": "表线 {surface:.1f} m ~ 海底水体限定", "en": "Surface {surface:.1f} m ~ seabed water column"},
    "step_pending": {"zh": "待运行", "en": "Pending"},
    "step_running": {"zh": "运行中", "en": "Running"},
    "step_done_fmt": {"zh": "{name} · {detail}", "en": "{name} · {detail}"},
    "step_esu_fmt": {"zh": "{n} ESU · 已叠加", "en": "{n} ESU · overlaid"},
    "step_schools_count_fmt": {"zh": "{n} 群", "en": "{n} schools"},
    "plot_title_fmt": {
        "zh": "深度 (m) · {channel} · Sv (dB re 1 m⁻¹)",
        "en": "Depth (m) · {channel} · Sv (dB re 1 m⁻¹)",
    },
    "plot_title_default": {"zh": "深度 (m) · Sv (dB re 1 m⁻¹)", "en": "Depth (m) · Sv (dB re 1 m⁻¹)"},
    "probe_ping": {"zh": "Ping", "en": "Ping"},
    "probe_depth": {"zh": "深度", "en": "Depth"},
    "probe_cursor": {"zh": "游标", "en": "Cursor"},
    "probe_cursor_fmt": {"zh": "Ping #{ping:,} · {depth:.2f} m", "en": "Ping #{ping:,} · {depth:.2f} m"},
    "probe_sv": {"zh": "Sv（去噪）", "en": "Sv (clean)"},
    "probe_sv_fmt": {"zh": "{sv:.1f} dB", "en": "{sv:.1f} dB"},
    "probe_gps": {"zh": "GPS", "en": "GPS"},
    "probe_empty": {"zh": "移动鼠标查看数值", "en": "Move cursor to inspect"},
    "insp_tab_params": {"zh": "参数调优", "en": "Parameters"},
    "insp_tab_tables": {"zh": "积分与鱼群表", "en": "Integration & Schools"},
    "insp_tab_qc": {"zh": "质检 · 多频", "en": "QC · Multi-freq"},
    "insp_btn_open_stats": {"zh": "打开详细统计表", "en": "Open Stats Table"},
    "insp_integration_group": {"zh": "回声积分单元", "en": "Integration Cells"},
    "insp_schools_group": {"zh": "鱼群清单", "en": "School List"},
    "insp_qc_group": {"zh": "质检摘要", "en": "QC Summary"},
    "insp_qc_status": {"zh": "状态", "en": "Status"},
    "insp_qc_sv_range": {"zh": "Sv 范围", "en": "Sv Range"},
    "insp_qc_nan_ratio": {"zh": "NaN 比例", "en": "NaN Ratio"},
    "insp_qc_bottom": {"zh": "底线连续性", "en": "Bottom Continuity"},
    "insp_qc_none": {"zh": "未检查", "en": "Not checked"},
    "nav_all_pings_fmt": {"zh": "全航程 {pings:,} pings", "en": "Full track {pings:,} pings"},
    "var_empty_hint": {"zh": "导入 Raw 文件后可查看变量", "en": "Import Raw files to view variables"},
    "dock_bottom_title": {"zh": "区域与日志", "en": "Regions & Log"},
    "empty_title": {"zh": "开始探索声学数据", "en": "Explore Acoustic Data"},
    "empty_subtitle": {"zh": "导入 Raw 文件，或打开已有项目继续分析。", "en": "Import Raw files or open a project to continue your analysis."},
    "empty_btn_import": {"zh": "导入 Raw 文件", "en": "Import Raw Files"},
    "empty_btn_open": {"zh": "打开项目", "en": "Open Project"},
    "empty_recent_title": {"zh": "最近项目", "en": "Recent Projects"},
    "empty_hint": {"zh": "Ctrl+I 导入 · 可从工具栏打开面板", "en": "Ctrl+I to import · Open panels from the toolbar"},
    "context_no_file": {"zh": "未打开文件", "en": "No file open"},
    "context_channel_fmt": {"zh": "通道: {channel}", "en": "Channel: {channel}"},
    "context_shape_fmt": {"zh": "{pings} pings × {samples} samples", "en": "{pings} pings × {samples} samples"},
    "fileset_default_name": {"zh": "自定义预设", "en": "Custom Preset"},
    "surface_bottom_group": {"zh": "表线与底部检测", "en": "Surface & Bottom Detection"},
    "btn_redetect_bottom": {"zh": "重检底线", "en": "Re-detect Bottom"},
    "btn_manual_draw": {"zh": "手动绘制", "en": "Draw Manually"},
    "analysis_tools_group": {"zh": "质量检查与专项分析", "en": "Quality & Analysis Tools"},
    "region_count_fmt": {"zh": "{n} 个区域", "en": "{n} regions"},
    "integration_summary_headers": {"zh": ["ESU", "深度层", "平均 Sv", "密度(ind/ha)"], "en": ["ESU", "Depth Layer", "Mean Sv", "Density (ind/ha)"]},
    "msg_real_sed_need_single_raw": {"zh": "真实 SED 需要单个 Raw 文件的分裂波束数据，请单独导入 Raw 文件。", "en": "Real SED requires split-beam data from a single Raw file. Import one Raw file."},
}


def T(key: str, **kwargs) -> str:
    """获取当前语言的文本，支持格式化参数。

    Parameters
    ----------
    key : str
        文本键名
    **kwargs
        格式化参数

    Returns
    -------
    str
        当前语言的文本
    """
    entry = _TEXTS.get(key)
    if entry is None:
        return key  # fallback: 返回键名
    text = entry.get(_current_language, entry.get("zh", key))
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError):
            return text
    return text


def set_language(lang: str):
    """设置当前语言。

    Parameters
    ----------
    lang : str
        语言代码: "zh" 或 "en"
    """
    global _current_language
    if lang in ("zh", "en") and lang != _current_language:
        _current_language = lang
        language_events.changed.emit()


def get_language() -> str:
    """获取当前语言代码。"""
    return _current_language


def get_supported_languages() -> list[str]:
    """获取支持的语言列表。"""
    return ["zh", "en"]
