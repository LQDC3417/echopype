# 会话交接文档

> 本文档用于新会话或新 agent 接手。历史项目总结详见 [`docs/project-summary-2026-12-28.md`](docs/project-summary-2026-12-28.md)。

## 基本信息
- 最后更新：2026-12-30
- 工作目录：`D:\Administrator\Desktop\echopype`
- 当前分支：`master` @ `bed63a3`（领先 `origin/master` 21 个本地提交，未推送远端；代码仍标记 v2.0.1，待后续统一打版打包）
- 项目：**Echogram（fish-acoustics）** —— 基于 echopype 0.11.x 的 EK80 淡水鱼类资源评估桌面程序（PySide6 + PyOpenGL）
- 解释器：`D:\Program Files\Anaconda\python.exe`（Python 3.13.5 + echopype 0.11.1）
- 用户：dcc，博士研究生，内陆淡水声学 / 水库鱼类资源精准评估

## 当前进度（至 2026-12-30）
- **v2.0.1 P0 修复**（`78cb33b` + `3dfc8d1`，2026-12-28）：逐 ping 2D 垂直坐标与最长有效剖面、真实水深 `depth` 统一、底线 `offset_m` 符号统一与异常跳变剔除、鱼群横向单位与只读保护、原子导出与 GUI 异常保护。
- **昼光工作台与科学准确性批量升级**（2026-12-28 ~ 29）：
  - 昼光 UI 移植 + 色标/OpenGL 文字隔离、`tau_effective` 合并与 `CheckState` 修复。
  - R07/R09/R10/R11 科学计算修复（线性域 Sv 平均、PLDL 完整脉宽、积分网格对齐表线、全缺测 ping ABC 保留缺失）。
  - 双联 TS 单目标声图（脉冲条 + 框选统计 + 悬停联动虚线十字）及 Sv/TS 统一叠加样式持久化。
- **Polish-1（`3b536aa`）**：底线/表线编辑跨 Sv/TS 同步、A02（“更新底线”写回 `line_manager`）、R05（任务修订号过期拦截）。
- **Polish-2（`015601b`）**：R04（多通道 `.ep` 重开全通道标过期，含遗留单状态与非活动通道掩膜校验）、有界 RAW 重定位与校验和区分、异步 `VerifyProjectRawWorker` 与 `_release_worker(after_release)` 无竞态链。
- **Polish-3（`cbbc8ea`）**：R12 英文模式全面中英双语清理（菜单/侧栏/`presets.yaml`/handlers/workers），确认 A03 已解决，闭环 Polish-1 的 4 条 Minor。**至此 `docs/release-notes-2.0.1.md` 列出的 9 项 P1/P2 全部清零。**
- **深度精简 + 清白十字（`9a33473` + `ff8f99f` → `db69175`）**：移除 Sv 单目标白色 `+` 十字（保留 `set_single_targets` → `targets_changed` 信号桥、TS 脉冲条与联动虚线十字）；删除 3 个线段工具（`局部重检底线`/`插值补全断线`/`擦除选中段`）及 12 个废文件/旧测试，净减 **3,833** 行（42 文件 `+237/-4,070`）；顶栏精简为 **5 个菜单（文件/编辑/视图/线段/帮助）**，复现与回放收进 `文件 → 高级`，左栏仅留摘要与 RAW 列表，预设仅留 `reservoir`/`default`，信息页新增「完整结果表」按钮接入 `StatsDialog`。
- **显示收口与 Real SED 导出（`2c41eab` + `bed63a3`）**：统一 3 套色标 UI 顺序与默认范围（`viridis`，`-90 ~ -30 dB`），`nav_pending` 改为「待设置分析区域」；`ExportDialog` 补齐 Real SED 导出（`sed_targets.csv`、`sed_grid.csv`、Excel「单体目标」「SED网格」表，沿用原子写/覆盖确认/过期拦截）。
- **验证基线**（2026-12-29 ~ 30 实测）：
  - `ruff check src tests`、`compileall -q src tests`、`git diff --check` 全部通过。
  - 默认 offscreen `pytest -q`（`bed63a3`）：**`477 passed, 41 skipped, 3 warnings`**（3 条为 `test_renderer_interaction.py:23` 既有 `QMouseEvent` 弃用提示）。
  - 真实 178MB RAW 全套 `pytest --run-real-data -q`（`db69175`）：**`515 passed, 1 skipped, 5 warnings`**（101.47s；唯一跳过项为外部目录 `D:/data/test/raw`）。
- **尚未验收**：335 RAW / 31.29 GiB 大批量处理与内存曲线；同一份 RAW 与商业声学软件逐项积分数值对照；最新 `master` 的 PyInstaller 重新打包与 `--smoke-test`（本地 `dist/` 仍为旧版）。

## 待办任务
1. 继续按模块打磨剩余功能（如去噪交互、回声积分/导出细节、`school.py` ↔ `shoal_extraction.py` 循环调用与重复算 DataFrame、底线小断线等）。
2. 收尾后统一更新版本号 / 发布说明、重新打包绿色版 `Echogram.exe` 并运行 `Echogram.exe --smoke-test` 自检。
3. 关掉占用窗口后清理剩余 5 个已合入工作树（`polish1-lines-toolchain`、`polish2-import-reopen-codex`、`polish3-i18n-and-minors`、`slim-core-viz`、`slim-gui`）。
4. 软著未决项：申请信息与权属确认；`shoal_extraction.py` Matecho 来源与许可核对；第三方组件许可核查；Windows 多分辨率 / 150% DPI 真机验收与鉴别材料（见 [`docs/software-copyright-freeze.md`](docs/software-copyright-freeze.md)）。
5. 科研数值对标与大批量处理验证；v3.0 TS 模型反演规划。

## 仓库与工作区状态
- `master`（`bed63a3`）与所有本地工作树均 100% 干净，未推送远端（`origin/master` 仍为 `ab07829`）。
- 已安全删除 5 个已合入分支与 worktree：`ui-redesign-v2`、`batch1-sci-fixes`、`batch2-sed-echogram`、`batch2b-perf-sed-pulses`、`batch3-overlay-style`。
- 仍有 5 个已合入 worktree 因 Windows/其他程序占用暂留本地（对应 5 个已结束 worker 终端已归档释放）：`polish1-lines-toolchain`、`polish2-import-reopen-codex`、`polish3-i18n-and-minors`、`slim-core-viz`、`slim-gui`。
- 保留 1 个未合入对比分支：`LQDC3417/polish2-import-reopen`（`6adc3e5`，Claude DeepSeek V4 Pro 版 Polish-2）。
- 远端分支未动：`origin/master`、`origin/master1`、`origin/mimo_ui`。

## 遇到的坑（经验教训）—— 只增不删

### 坑1：echopype 0.11 导入时静默禁用 INFO 日志
- **原因**：echopype 导入时调用 `logging.disable(30/WARNING)`。
- **解决**：`import echopype` 后立即加 `logging.disable(logging.NOTSET)`。

### 坑2：merge_aligned 重建 Dataset 的硬性要求，缺失即 KeyError
- **解决**：复制全部标量变量（`sound_absorption`/`sound_speed`/`frequency_nominal` 等）；per-ping 变量（`gain_correction`/`sa_correction`/`tau_effective`）按 `sort_idx` 拼接再按 `keep` 过滤；`channel` 维度保留原始字符串。

### 坑3：多文件合并禁止 ep.combine_echodata
- **原因**：EK80 不同文件 `WBT_filter_n` 维度长度冲突报 `AlignmentError`。
- **解决**：多文件 Sv 合并只用 `merge_aligned()`。

### 坑4：GUI 启动方式
- **解决**：必须从项目根目录运行 `python -m src.app`（`start_gui.bat` 已配置），不要用 `python src/app.py`。

### 坑5：DARK_THEME 曾是 LIGHT_THEME 别名 / 主题回归浅色昼光风 v2
- **解决**：唯一主题真源为 `src/gui/theme.py`（当前为浅色科学仪器风 `LIGHT_THEME`，`DARK_THEME` 仅为兼容别名）。

### 坑6：本机多 Python 环境易混淆
- **解决**：本项目统一用 `D:\Program Files\Anaconda\python.exe`（Python 3.13.5 + echopype 0.11.1）。

### 坑7：Windows git LF→CRLF 警告
- **解决**：纯外观提示，忽略即可。

### 坑8：逐 ping 2D 垂直坐标与真实水深 depth
- **解决**：统一用逐 ping 2D 真实水深 `depth`（无 `depth` 回退 `echo_range`），取最长有效剖面，不钳平尾部 `NaN`。

### 坑9：底线 offset_m 符号统一为 `- offset_m`
- **解决**：三种底线算法统一 `- offset_m`（向上抬离海底盲区）；`detect_bottom_basic` 无命中返回 `NaN`；增强算法将异常跳变置为 `NaN`。

### 坑10：EK80 回波编码模式不能用 beam_type 判断
- **解决**：必须读取 `waveform_encode_descr`。

### 坑11：多通道渲染器撤销栈按线名共享会跨通道污染
- **解决**：按通道隔离或清空渲染器编辑历史。

### 坑12：直接原地覆写导出文件与 PyInstaller 缺隐式依赖
- **解决**：所有导出（netCDF、CSV、Excel、Zarr）走同目录临时文件原子替换（Zarr 失败回滚）；打包保留 `unittest` 并带上 echopype YAML 数据文件；用 `Echogram.exe --smoke-test` 自检。

### 坑13：VerifyProjectRawWorker 自定义 finished 信号在线程退出前触发
- **现象**：在 `finished` 回调内直接 `_start_worker(MergeFilesWorker)` 会被 `current.isRunning()` 静默拦截。
- **解决**：`MainWindow._release_worker(worker, after_release=...)` 确认 `isRunning()` 为 `False` 且清空 `_current_worker` 后再启动下一阶段 Worker。

### 坑14：EchogramRenderer.set_single_targets 是 TS 声图的事件桥
- **现象**：移除 Sv 白色 `+` 十字时若直接删掉 `set_single_targets` / `targets_changed`，会断掉 TS 双声图与 `SedStatsDialog` 更新。
- **解决**：保留 `set_single_targets(targets_df)` 仅转发 `self.targets_changed.emit(targets_df)`，仅删除 `_draw_single_targets()` 与缓存。

### 坑15：WorkBuddy 限制 / 备用验收模型约定
- **现象**：2026-12-29 晚间 WorkBuddy 触发 HTTP 403 / 11140（异常活动限制）。
- **解决**：若后续 Claude（WorkBuddy）不可用，改用 **Helium（`max`）** 执行独立验收。

## 关键文件
- `src/core/merge.py`：`merge_aligned()` 多文件合并唯一入口。
- `src/core/acoustic.py`：RAW 打开与 Sv 计算。
- `src/core/processing.py`：`remove_noise()` 统一去噪入口（遗留 `src/core/noise.py` 已删除）。
- `src/core/bottom_detection.py`：三种底线检测（offset 统一 `- offset_m`）。
- `src/core/region.py`：分析区域裁剪（同步作用于 `Sv` 与 `Sv_corrected`）。
- `src/core/school.py`、`src/core/shoal_extraction.py`：鱼群检测与高级提取（存在循环委托，待后续整理）。
- `src/core/integration.py`、`src/core/sed.py`、`src/core/export.py`：回声积分、Real SED、原子导出（含 Real SED CSV/Excel）。
- `src/core/ep_project.py`：`.ep`（HDF5 1.3）、有界 RAW 重定位、`classify_raw_files()`、`verify_raw_files()`。
- `src/core/quality.py`、`src/core/multifreq.py`：保留核心算法（对应 GUI 菜单/弹窗已精简移除）。
- `src/gui/main_window.py` + `src/gui/handlers/{file,processing,analysis,interaction}_handlers.py`：5 菜单主窗口与 4 个 Mixin。
- `src/gui/left_panel.py`：精简后仅留「调查文件」摘要与 RAW 列表。
- `src/gui/property_panel.py`：处理/积分/线段（6 按钮）/显示/信息（含「完整结果表」按钮接入 `StatsDialog`）。
- `src/gui/workers.py`：QThread 后台任务（含 `VerifyProjectRawWorker`、`guard_line_result`）。
- `src/gui/export_dialog.py`：netCDF / CSV / Excel / Zarr 导出（含 Real SED）。
- `src/gui/theme.py`、`src/gui/i18n.py`：浅色昼光主题与中英文双语字典（含英文 UI 无中文回归测试 `tests/test_i18n_english_ui.py`）。
- `src/viz/opengl_renderer.py`、`src/viz/sed_echogram.py`、`src/viz/echogram_viewport.py`：Sv 主声图（无单目标 `+` 十字）、TS 脉冲双声图与联动虚线十字。
