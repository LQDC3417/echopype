# 会话交接文档

> 本文档用于新会话或新 agent 接手。项目总结与基线元数据详见 [`docs/project-summary-2026-12-28.md`](docs/project-summary-2026-12-28.md)。

## 基本信息
- 最后更新：2026-12-28
- 工作目录：`D:\Administrator\Desktop\echopype`
- 当前分支：`master`（唯一本地分支；代码基线 `3dfc8d1` / v2.0.1，含本次收尾文档提交共领先 `origin/master` 3 个本地提交，未推送远端）
- 项目：**Echogram（fish-acoustics）** —— 基于 echopype 0.11.x 的 EK80 淡水鱼类资源评估桌面程序（PySide6 + PyOpenGL）
- 解释器：`D:\Program Files\Anaconda\python.exe`（Python 3.13.5 + echopype 0.11.1）
- 用户：dcc，博士研究生，内陆淡水声学 / 水库鱼类资源精准评估

## 当前进度
- **v2.0.1 P0 修复已完成**（`78cb33b` + `3dfc8d1`，2026-12-28）：逐 ping 2D 垂直坐标与最长有效剖面、真实水深 `depth` 统一、底线 `offset_m` 符号统一与异常跳变剔除、鱼群横向单位与只读保护、原子导出与 GUI 异常保护；发布说明见 [`docs/release-notes-2.0.1.md`](docs/release-notes-2.0.1.md)。
- **v2.0.0 已发布**（2026-12-22，标签 `v2.0.0` @ `56f5b52`）：`34ed3cb` 跨通道线段撤销隔离 + 调查信息标脏；`acf4a78` 版本 2.0.0；`537f8bd` PyInstaller 数据文件与 unittest 修复；`56f5b52` 用户指南与 [`docs/release-notes-2.0.0.md`](docs/release-notes-2.0.0.md)。
- **验证基线**（2026-12-28 实测）：`ruff check src tests scripts` 通过；`compileall -q src tests scripts` 通过；默认套件 `370 passed, 41 skipped, 3 warnings`；`--run-real-data` 记录为 `410 passed, 1 skipped`；`git diff --check` 通过。
- **历史验收**：2026-09-26 验收记录 10 RAW（约 1.05 GB）保存重开 + 49 格 replay 一致（[`docs/acceptance-2026-09-26.md`](docs/acceptance-2026-09-26.md)）。
- **尚未验收**：335 RAW / 31.29 GiB 大批量处理与内存曲线；同一份 RAW 与商业声学软件逐项积分数值对照。

## 待办任务
1. 修复 v2.0.1 发布说明列出的 9 项 P1/P2 待修项（R04、R05、R07、R09、R10、R11、A02、A03、R12）。
2. 按需重新打包 v2.0.1+ 绿色版并运行 `Echogram.exe --smoke-test` 自检。
3. 软著未决项：申请信息与权属确认；`shoal_extraction.py` Matecho 来源与许可核对；第三方组件许可核查；Windows 多分辨率 / 150% DPI / 中英文窄栏真机验收与前后连续各 30 页源程序及同版手册鉴别材料（见 [`docs/software-copyright-freeze.md`](docs/software-copyright-freeze.md)）。
4. 科研数值对标与大批量处理验证。
5. v3.0 TS 模型反演规划（尚未开始，见 [`docs/analysis-matecho-comparison.md`](docs/analysis-matecho-comparison.md)）。

## 仓库与工作区状态
- 工作区干净，本地仅 `master` 一个分支。
- 标签：`v2.0.0`（`56f5b52`）与附注标签 `archive/ui-redesign`（`a59172cc60f216e7b1d720523428478054a74b56`）。
- worktree：主工作树 + 2 个 Orca 锁定 worktree（`.orca-preparing` 下，detached HEAD `56f5b52`），保持原状，不要执行 `git worktree prune` 或强制移除。
- `.git/info/exclude` 写入 4 项本地研究/对标路径，保留在本地不随公开推送上传。
- `outputs/archive-2026-12-28/`（被 Git 忽略）存放 UI 截图与历史时间线 HTML。
- 未重新打包（本地 `dist/` 仍为 2026-12-22 的 v2.0.0 产物）；未打 `v2.0.1` 标签；未推送远端。
- 跨文档口径差异见 [`docs/project-summary-2026-12-28.md`](docs/project-summary-2026-12-28.md) §4。

## 遇到的坑（经验教训）—— 只增不删

### 坑1：echopype 0.11 导入时静默禁用 INFO 日志
- **现象**：`logger.info` 全部不输出、无报错，但 `print` 正常。
- **原因**：echopype 导入时调用 `logging.disable(30/WARNING)`，全局级别覆盖。
- **解决方案**：`import echopype` 之后立即加 `logging.disable(logging.NOTSET)`。
- **预防**：调试时若 info 日志全无但 print 正常，优先怀疑第三方库劫持 logging。

### 坑2：merge_aligned 重建 Dataset 的硬性要求，缺失即 KeyError
- **现象**：合并后噪声去除报 `KeyError: No variable named 'sound_absorption'`；海底检测 `.sel` 失败。
- **原因**：`merge_aligned()` 早期只保留 Sv/echo_range/depth，丢弃了标量校准变量与 channel 维度字符串。
- **解决方案**（`f68656a`）：复制全部标量变量（`if da.ndim == 0`，如 sound_absorption/sound_speed/frequency_nominal）；per-ping 变量（gain_correction/sa_correction）先按 `sort_idx` 拼接再按 `keep` 过滤；channel 维度保留**原始字符串**（如 `'WBT 401661-15 ES200-7C_ES'`）。
- **预防**：`merge_aligned` 的 Dataset 必须同时满足 echopype 内部 `detect_seafloor` / `compute_Sv` / `remove_background_noise` 的完整变量依赖。

### 坑3：多文件合并禁止 ep.combine_echodata
- **现象**：导入多个 `.raw` 报 `AlignmentError: cannot reindex or align along dimension 'WBT_filter_n' because of conflicting dimension sizes: {23, 95}`。
- **原因**：`ep.combine_echodata()` 合并不同 EK80 文件时，滤波器系数长度不同导致维度冲突。
- **解决方案**：多文件 Sv 合并**只**用 `merge_aligned()`，不调用 `combine_echodata()`；`combine_echodata` 仅用于单文件。
- **预防**：任何跨文件合并场景，先确认是否涉及 EK80 的 `WBT_filter_n` 等长度可变的元数据维度。

### 坑4：GUI 启动方式
- **现象**：`python src/app.py` 报 `ModuleNotFoundError: No module named 'src.gui'`。
- **原因**：`sys.path[0]` 变为 `src/` 而非项目根。
- **解决方案**：必须 `python -m src.app`（从项目根目录运行）。
- **预防**：`start_gui.bat` 已用 `cd /d D:\Administrator\Desktop\echopype` + `python -m src.app`，双击即可；不要改成 `python src/app.py`。

### 坑5：DARK_THEME 曾是 LIGHT_THEME 别名
- **现象**：深色主题实际渲染为浅蓝白。
- **原因**：`theme.py` 中 `DARK_THEME` 定义为 `LIGHT_THEME` 别名。
- **解决方案**：`b173af2` 重写为真深色；`LIGHT_THEME = DARK_THEME` 仅作兼容别名保留。
- **预防**：主题常量别名要检查是否指向同一字典对象。

### 坑6：本机多 Python 环境易混淆
- **现象**：命令行 `python` 可能指向非预期解释器。
- **原因**：本机 7 个独立环境（D:\Python313、D:\Python314 默认、Anaconda base 3.13.5、cowagent、echopype_env、r_env、UV；另有 QGIS 自带 3.12.11）。
- **解决方案**：本项目用 Anaconda base `D:\Program Files\Anaconda\python.exe`（Python 3.13.5）；echopype 0.11.1。
- **预防**：涉及依赖安装/运行前先确认解释器；QGIS 包用 `cmd /c "call "D:\Program Files\QGIS\bin\o4w_env.bat" && python -m pip install 包名"`。

### 坑7：Windows git LF→CRLF 警告
- **现象**：`git add`/`git diff` 大量 `LF will be replaced by CRLF` 警告。
- **原因**：Windows 换行符自动转换。
- **解决方案**：纯外观问题，忽略即可，不影响提交内容。

### 坑8：主题从深色回归浅色科学仪器风 v2
- **现象**：深色主题不再是当前视觉规范；按深色样式改 UI 会与当前浅色界面不一致。
- **原因**：v2 浅色三栏工作台（`fde7c45`）及后续视觉规范回归浅色科学仪器风，`DESIGN.md` §3a 规定配色 token。
- **解决方案**：唯一主题真源为 `src/gui/theme.py`；`DARK_THEME` 再次作为兼容别名保留，`LIGHT_THEME` 为当前主题。
- **预防**：改主题或配色前先读 `DESIGN.md` §3a；不要按旧交接里“深色主题已完成”的描述行事。

### 坑9：只取第 0 ping 的垂直坐标或混用 echo_range 与 depth 会导致深水目标截断/错层
- **现象**：真实样本第 0 ping 仅到 `20.998 m`、后续 ping 到 `100 m`；只取第 0 ping 会把深水目标截断，混用 `echo_range` 与 `depth` 会错层。
- **原因**：垂直坐标是逐 ping 2D 数组而非标量；旧实现盲取第 0 ping 或把尾部 `NaN` 钳平为常数。
- **解决方案**（`78cb33b`）：统一用逐 ping 2D 真实水深 `depth`（无 `depth` 回退 `echo_range`），取最长有效剖面，不钳平尾部 `NaN`。
- **预防**：任何深度/采样索引转换、底线、鱼群、网格计算前先确认使用逐 ping 2D 坐标。

### 坑10：底线 offset_m 符号不统一会把底线压入海底
- **现象**：`detect_bottom_enhanced` 与 `detect_bottom_afsc` 原为 `+ offset_m`，会把底线压入海底。
- **原因**：三种底线算法的 `offset_m` 符号未统一。
- **解决方案**（`78cb33b`）：统一为 `- offset_m`（向上抬离海底盲区）；`detect_bottom_basic` 逐 ping 2D 查找，无阈值命中返回 `NaN`；增强算法将异常跳变置为 `NaN`。
- **预防**：改底线算法先核对 `offset_m` 符号与回归测试。

### 坑11：EK80 回波编码模式不能用 beam_type 判断
- **现象**：用 `beam_type` 判定 EK80 回波编码模式会得到错误结果。
- **原因**：`beam_type` 不携带编码模式信息。
- **解决方案**：必须读取 `waveform_encode_descr` 判断编码模式。
- **预防**：涉及 EK80 编码/解码路径时以 `waveform_encode_descr` 为准，不看 `beam_type`。

### 坑12：多通道渲染器撤销栈按线名共享会导致跨通道数据污染
- **现象**：切换通道后声图撤销把 B 通道的表线改成 A 通道的历史值。
- **原因**：渲染器撤销/重做栈按 `line_id`（线名）索引，不同通道同名线（如 `surface`、`bottom`）共享历史。
- **解决方案**（`34ed3cb`）：按通道隔离或清空渲染器编辑历史，覆盖声图右键、键盘与主窗口撤销入口。
- **预防**：跨通道测试用合成双通道覆盖同名线场景。

### 坑13：直接原地覆写导出文件与 PyInstaller 缺隐式依赖
- **现象**：导出失败可能覆盖损坏旧文件；冻结版启动缺 `unittest` 与 echopype YAML 数据文件。
- **原因**：原实现直接原地写目标文件；打包未保留 `unittest` 隐式依赖，未带 echopype 数据文件。
- **解决方案**（`78cb33b`、`537f8bd`）：netCDF、CSV、Excel、Zarr 先写同目录临时路径再替换（Zarr 失败自动回滚）；打包保留 `unittest` 并带上 echopype YAML 数据文件；用 `Echogram.exe --smoke-test` 自检。
- **预防**：新增导出格式沿用原子写；改动打包配置后必跑 `--smoke-test` 与冻结版启动检查。

## 已完成的任务（历史记录）
- v2.0.1 P0 修复（2D 垂直坐标、底线 offset/校验、鱼群 ping 单位、原子导出）— 2026-12-28，`78cb33b`、`3dfc8d1`
- v2.0.0 发布（跨通道撤销隔离、调查信息标脏、打包数据文件与 unittest、用户指南）— 2026-12-22，`34ed3cb`、`acf4a78`、`537f8bd`、`56f5b52`，标签 `v2.0.0`
- 浅色三栏工作台与软著审查 — 2026-11-30，`fde7c45`、`125d1ab`（[`docs/review-2026-11-30.md`](docs/review-2026-11-30.md)）
- 淡水工作台加固与 10 RAW 验收 — 2026-09-24 ~ 09-28，`a4d61f2`、`3c545c8`（[`docs/acceptance-2026-09-26.md`](docs/acceptance-2026-09-26.md)）
- 多工作树整合、real-data 测试边界 — 2026-08-28 ~ 09-05
- 8 月早期：真实 SED、echopype 0.11.1 兼容、`.ep` 项目、`merge_aligned` 保留标量校准变量 — 2026-08-19 ~ 08-26

## 关键文件
- `src/core/merge.py`：`merge_aligned()` 多文件合并唯一入口（保留标量校准变量、per-ping 变量、原始字符串 `channel`）。
- `src/core/acoustic.py`：RAW 打开与 Sv 计算（`depth`、`echo_range`、`gain_correction`、`sa_correction`、标量校准变量）。
- `src/core/processing.py`：`remove_noise()` 统一去噪入口；`src/core/noise.py` 为遗留实现，GUI 主路径不依赖。
- `src/core/bottom_detection.py`：三种底线检测（offset 统一 `- offset_m`）。
- `src/core/region.py`：分析区域裁剪（同步作用于 `Sv` 与 `Sv_corrected`）。
- `src/core/school.py`、`src/core/shoal_extraction.py`：鱼群检测（横向阈值为 ping 序号）与高级鱼群提取（文件头注明参考 Matecho `EchoGroupExtraction.m`）。
- `src/core/integration.py`、`src/core/sed.py`、`src/core/multifreq.py`：回声积分、SED、多频 ABC。
- `src/core/ep_project.py`、`src/core/export.py`：`.ep`（HDF5，格式 1.3）与原子导出。
- `src/gui/main_window.py` + `src/gui/handlers/{file,processing,analysis,interaction}_handlers.py`：`MainWindow` 与 4 个 Mixin。
- `src/gui/workers.py`：QThread 长任务（导入、去噪、底线、积分等）。
- `src/gui/theme.py`：v2 浅色科学仪器风唯一主题真源；`DARK_THEME` 为兼容别名。
- `src/gui/i18n.py`：`T()` 中英文文案。
- `src/viz/opengl_renderer.py`：声图、叠加与线段编辑撤销栈。
- `src/gui/assets/icons/`（26 个 SVG）、`src/gui/assets/presets.yaml`：随包资源。
- `tests/test_ek80_cw_equation.py`：EK80 CW 方程复核测试。
- `AGENTS.md`、`DESIGN.md`、`pyproject.toml`、`README.md`：项目约定、视觉规范、依赖与说明。

## 相关资源
- echopype 版本：0.11.1；`.ep` 项目文件格式 1.3（HDF5）。
- 发布说明：[`docs/release-notes-2.0.1.md`](docs/release-notes-2.0.1.md)、[`docs/release-notes-2.0.0.md`](docs/release-notes-2.0.0.md)
- 审查与软著：[`docs/review-2026-11-30.md`](docs/review-2026-11-30.md)、[`docs/software-copyright-freeze.md`](docs/software-copyright-freeze.md)
- 用户指南：[`docs/user-guide.md`](docs/user-guide.md)
- 验收记录：[`docs/acceptance-2026-09-26.md`](docs/acceptance-2026-09-26.md)
- Matecho 对照路线：[`docs/analysis-matecho-comparison.md`](docs/analysis-matecho-comparison.md)
- 项目总结：[`docs/project-summary-2026-12-28.md`](docs/project-summary-2026-12-28.md)
- 常用命令（项目根目录）：启动 `python -m src.app`；测试 `python -m pytest -q`（真实数据加 `--run-real-data`）；Lint `python -m ruff check src tests`；语法 `python -m compileall -q src tests`。
