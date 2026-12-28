# Echogram（fish-acoustics）项目总结 2026-12-28

## 1. 标题与基线元数据

| 项目 | 值 |
|------|-----|
| 总结日期 | 2026-12-28 |
| 当前主线 | `master`，基于 v2.0.1 代码基线 `3dfc8d1`（`chore: bump version to 2.0.1 and add release notes`） |
| 功能修复提交 | `78cb33b`（2D 垂直坐标、底线 offset/校验、鱼群 ping 单位、原子导出） |
| 本地仓库收尾状态 | `mimo_ui`（`3dfc8d1`）已 fast-forward 合入 `master`；未重新打包 v2.0.1 绿色版；未打 `v2.0.1` 标签；未推送远端（`master` 含本次收尾文档提交共领先 `origin/master` 3 个提交：`78cb33b`、`3dfc8d1` 两个 v2.0.1 代码/发布说明提交 + 本次 2026-12-28 收尾文档提交） |
| 项目定位 | `fish-acoustics` / Echogram GUI —— 基于 echopype 0.11.x 的 EK80 淡水鱼类资源评估桌面程序（PySide6 + PyOpenGL），纯桌面 GUI；`scripts/` 仅作专项基准导出与对照脚本，不参与主流程 |
| 运行环境 | `pyproject.toml` 要求 Python `>=3.11,<3.14`；本次验证环境为 Anaconda Python 3.13.5、echopype 0.11.1、PySide6 6.9.0、PyOpenGL；共 13 个直接依赖（详见 [`pyproject.toml`](../pyproject.toml)） |
| 代码规模（2026-12-28 实测） | `src/` 54 个 Python 文件、18,518 行；`tests/` 57 个 Python 文件、8,934 行；`scripts/` 3 个 Python 脚本；`src/gui/assets/icons/` 26 个 SVG 图标；主线累计 112 个提交（截至 v2.0.1 代码基线 `3dfc8d1` 共 111 个提交，计入本次 2026-12-28 收尾文档提交后 `master` 累计 112 个提交） |
| `.ep` 项目格式 | HDF5，格式版本 `1.3`，独立于软件版本管理 |
| 许可 | 根目录 MIT 声明；第三方组件按各自许可分发，主要为 echopype（Apache-2.0）与 PySide6/Qt（LGPLv3） |

## 2. 系统架构与模块地图

```
RAW / .ep (v1.3)
  -> src/core/acoustic.py                          open_raw / compute_Sv
  -> src/core/merge.py::merge_aligned()            多文件时间对齐 + 深度重采样
  -> 处理与检测层
     processing.py / noise.py / bottom_detection.py / region.py
     school.py / shoal_extraction.py / integration.py / sed.py
     density.py / multifreq.py / quality.py / replay.py
     ep_project.py / export.py
  -> src/gui/                                      MainWindow + 4 个 Mixin handlers + workers.py
  -> src/viz/opengl_renderer.py                    声图绘制、叠加与线段编辑
```

- **`src/core/acoustic.py`**：单文件 RAW 打开与 Sv 计算，产出 `echo_range`、`depth`、`gain_correction`、`sa_correction`、标量校准变量与 `source_filenames` 等。
- **`src/core/merge.py`**：`merge_aligned()` 是多文件合并唯一入口（时间排序、深度重采样、去重、保留标量校准变量与字符串 `channel` 标签）。
- **处理与检测**：`processing.py::remove_noise()` 为统一去噪入口（调用 echopype）；`noise.py` 为遗留实现，GUI 主路径不依赖；`bottom_detection.py` 提供 `detect_bottom_basic` / `detect_bottom_enhanced` / `detect_bottom_afsc`，`offset_m` 统一为 `- offset_m`，增强算法剔除异常跳变；`region.py` 裁剪分析区域并同时作用于 `Sv` 与 `Sv_corrected`；`school.py::detect_schools` 横向阈值单位为 ping 序号；`shoal_extraction.py` 为高级鱼群提取（文件头注明参考 Matecho `EchoGroupExtraction.m`）；`integration.py`、`sed.py`、`density.py`、`multifreq.py` 负责回声积分、单目标探测、密度与多频 ABC；`quality.py`、`replay.py`、`project_tables.py`、`provenance.py` 辅助质量检查、回放与溯源；`ep_project.py` 管理 `.ep` 读写与校验和；`export.py` 提供 netCDF、CSV、Excel、Zarr 原子导出。
- **GUI（`src/gui/`）**：`main_window.py` 通过 Mixin 拆分逻辑到 `handlers/file_handlers.py`、`processing_handlers.py`、`analysis_handlers.py`、`interaction_handlers.py`；长任务在 `workers.py` 的 QThread 中执行；`i18n.py` 的 `T()` 维护中英文成对文案；`theme.py` 为唯一主题真源。
- **渲染（`src/viz/`）**：`opengl_renderer.py` 负责声图、底线/鱼群/网格叠加与线段编辑撤销栈；`color_legend.py` 绘制色标。

核心架构不变量：

1. 原始 `Sv` 永不覆盖；去噪与手动 mask 写入 `Sv_corrected`，下游优先读 `Sv_corrected`，否则回退 `Sv`。
2. 多文件合并只用 `merge_aligned()`，禁止对多文件调用 `ep.combine_echodata()`。
3. `merge_aligned` 重建 Dataset 必须保留标量校准变量（`sound_absorption`、`sound_speed`、`frequency_nominal` 等）、per-ping 变量（`gain_correction` / `sa_correction`）与原始字符串 `channel` 标签。
4. 声学平均、积分、密度与 ABC 在 dB 域必须先转线性域（`utils.py::sv_to_linear`）。
5. 垂直坐标以逐 ping 2D 真实水深 `depth` 为基准（无 `depth` 时回退 `echo_range`），不得只取第 0 ping 或把尾部 `NaN` 钳平为常数。
6. 分析区域裁剪同时作用于 `Sv` 与 `Sv_corrected`，避免显示与计算读到不同变量。
7. 视觉规范为 v2 浅色科学仪器风，唯一真源为 `src/gui/theme.py`（见 [`DESIGN.md`](../DESIGN.md) §3a）；`DARK_THEME` 为兼容别名，不代表另一套深色主题。

## 3. 版本与里程碑演进

| 阶段 | 日期 | 代表提交 | 内容 |
|------|------|----------|------|
| 项目初始化 | 2026-05-31 | `49feee3` | 项目初始化（设计文档与实现计划） |
| 核心与桌面化 | 2026-08-19 ~ 08-26 | `17e6a5d`、`de6f111`、`73b2b77`、`b173af2`、`f68656a` | 真实分裂波束 SED、echopype 0.11.1 兼容、`.ep` 项目与文件导入重构、深色主题实验（后于 v2 回退为浅色）、`merge_aligned` 保留标量校准变量 |
| 多工作树整合与真实数据边界 | 2026-08-28 ~ 09-05 | `8b5051c`、`4b338b1`、`3247561`、`61ebaf5` | 工作树整合、real-data 测试边界隔离、高优先级回归修复、通道与 GPS 缺口修复；[`review-2026-09-05.md`](review-2026-09-05.md) |
| 淡水工作台加固与验收 | 2026-09-24 ~ 09-28 | `a4d61f2`、`3c545c8` | 多通道分析与导出流程修正；[`acceptance-2026-09-26.md`](acceptance-2026-09-26.md) 记录 10 RAW（约 1.05 GB）保存重开与 49 格 replay 一致 |
| 浅色三栏工作台与软著审查 | 2026-11-30 | `fde7c45`、`125d1ab` | 工作台与声学流程改进、积分口径修订；[`review-2026-11-30.md`](review-2026-11-30.md)、[`software-copyright-freeze.md`](software-copyright-freeze.md) 与[收工计划](superpowers/plans/2026-11-30-software-copyright-closeout.md) |
| v2.0.0 发布 | 2026-12-22 | `34ed3cb`、`acf4a78`、`537f8bd`、`56f5b52` | 跨通道线段撤销隔离、调查信息标脏、版本统一 2.0.0、PyInstaller 数据文件与 `unittest` 修复、用户指南与 [`release-notes-2.0.0.md`](release-notes-2.0.0.md)，标签 `v2.0.0` |
| v2.0.1 P0 修复 | 2026-12-28 | `78cb33b`、`3dfc8d1` | 逐 ping 2D 垂直坐标与最长有效剖面、真实水深 `depth` 统一、底线 `offset_m` 符号统一、增强底线异常跳变剔除、鱼群横向单位与只读保护、原子导出与 GUI 异常保护；[`release-notes-2.0.1.md`](release-notes-2.0.1.md) |

## 4. 2026-12-28 仓库收尾与分支收敛记录

- **分支收敛**：`mimo_ui`（`3dfc8d1`）以 fast-forward 方式合入 `master`，本地仅保留 `master` 分支。共清理 9 个本地分支（6 个 `-d` + 3 个 `-D`）：6 个已合入分支通过 `git branch -d` 正常删除：`LQDC3417/init`、`codex/echoview-scenario-workflow`、`codex/integrate-gui-worktrees`、`codex/real-data-test-boundaries`、`codex/ui-optimization`、`software-copyright-closeout-20261203`；3 个分支经前置核验后通过 `git branch -D` 删除：`mimo_ui`（已 `--ff-only` 合入 `master` 并核验 `git merge-base --is-ancestor mimo_ui HEAD` 成立，因远端 `origin/mimo_ui` 停留在 `56f5b52` 滞后于本地故使用 `-D`）、`codex/fix-sed-duplicate-ping-time`（已逐行核验代码与回归测试完全等价）、`ui-redesign`（已于 `a59172c` 创建附注归档标签 `archive/ui-redesign` 并移除独立 worktree）。
- **工作区清理**：4 项本地研究/对标路径写入 `.git/info/exclude`，继续保留在本地且不随公开推送上传；3 项辅助产物（UI 截图与历史时间线 HTML）移入被 Git 忽略的 `outputs/archive-2026-12-28/`；两个 Orca 锁定 worktree（`.orca-preparing` 下，detached HEAD `56f5b52`）保持原状，未执行 `git worktree prune` 或强制移除。
- **未执行事项**：未重新打包 v2.0.1 绿色版（`dist/` 仍为 v2.0.0 产物）；未打 `v2.0.1` 标签；未推送远端（`master` 含本次收尾文档提交共领先 `origin/master` 3 个提交：`78cb33b`、`3dfc8d1` 两个 v2.0.1 代码/发布说明提交 + 本次 2026-12-28 收尾文档提交，`origin/mimo_ui` 仍停留在 `56f5b52`）。
- **跨文档口径差异说明（6 项）**：
  1. Python 包元数据：`docs/software-copyright-freeze.md` 记录 `0.1.0`，`pyproject.toml` 当前为 `2.0.1`；
  2. 源码文件数：`docs/review-2026-11-30.md` 快照（`fde7c45`）为 55 个 Python 文件约 1.78 万行，当前 `src/` 为 54 个文件 18,518 行；
  3. 主题：`README.md` 仍写“蓝白色主题”等旧描述，当前为 `DESIGN.md` §3a 的浅色科学仪器风 v2（`DARK_THEME` 仅为兼容别名）；
  4. 审查未关闭项：`review-2026-11-30.md` 两项 P1/P2（跨通道渲染器撤销污染、调查信息未标脏）已在 v2.0.0（`34ed3cb`）关闭；
  5. 打包产物：`dist/` 仍为 2026-12-22 的 v2.0.0 产物，不是 v2.0.1；
  6. 过时描述：`AGENTS.md`、`docs/requirements-current.md`、`README.md` 存在个别滞后描述（如 `noise.py` 遗留实现、目录树未含较新文件），以 `src/` 实际代码为准。

## 5. 验证状态与测试边界

2026-12-28 在 `3dfc8d1` 本地实测（零失败）：

| 检查 | 结果 |
|------|------|
| `ruff check src tests scripts` | `All checks passed!`，退出码 0 |
| `compileall -q src tests scripts` | 退出码 0 |
| `QT_QPA_PLATFORM=offscreen pytest -q` | 370 passed、41 skipped、3 warnings（23.70 秒），退出码 0 |
| `git diff --check` | 通过 |

- 上述 3 条警告来自 `tests/test_renderer_interaction.py::test_pan_mode_uses_left_drag_to_move_echogram` 的 Qt `QMouseEvent` 构造器弃用提示。
- [`release-notes-2.0.1.md`](release-notes-2.0.1.md) 记录：默认套件 370 passed、41 skipped；完整真实 RAW 套件 `--run-real-data` 为 410 passed、1 skipped（唯一跳过项缺少 `D:/data/test/raw` 目录）；真实样本 `20250706SCSK-D20250706-T024009.raw` 垂直坐标恢复至 `99.998 m`，40–50 m 注入鱼群检出 175,000 像素（修复前 0）；打包产物本机通过 GUI 启动响应与 `Echogram.exe --smoke-test` 自检。这些是本轮记录值，本次未重新打包复跑。
- **测试边界**：默认套件不读本地 RAW（40 项真实数据测试默认跳过）；通过数会随 `--run-real-data` 与本地数据变化，不将固定通过数硬编码为验收门槛；`QT_QPA_PLATFORM=offscreen` 不能替代真机 OpenGL 上下文、多分辨率与 150% DPI 的人工验收；通过测试不能代替未覆盖缺陷验证与科研数值对照。

## 6. 已知遗留问题（P1/P2 技术债与工程限制）

v2.0.1 发布说明列出的 9 项 P1/P2 待修项：

1. **R04**：多通道 `.ep` 重开仅标记活动通道过期；
2. **R05**：后台积分/检测期间编辑底线缺乏输入修订号校验；
3. **R07**：鱼群/摘要仍在 dB 域平均；
4. **R09**：SED PLDL 脉宽被阈值截断；
5. **R10**：网格未对齐表线；
6. **R11**：多频 ABC 将全缺测 ping 计为 0；
7. **A02**：“更新底线”按钮未同步 `line_manager`；
8. **A03**：多频弹窗频率单位显示为 `MHz`；
9. **R12**：预设默认名称缺失翻译键与部分硬编码中文提示。

科研与工程限制：

- 尚未用同一份 RAW 与商业声学软件完成逐项积分数值对照；
- 尚未验收 335 RAW / 31.29 GiB 大批量处理与长批处理内存曲线；
- 尚未在全新无 Python 的 Windows 机器上验证绿色版全功能；
- 暂无安装程序；
- 高级鱼群提取模块的 Matecho 来源与许可核对仍在进行中。

## 7. 软著与合规未决项

已在 v2.0.0 关闭的工程项：

- 跨通道渲染器线段撤销/重做隔离、调查名称/地点修改标脏（`34ed3cb`）；
- 跨项目撤销清栈、新建/打开/关闭/最近项目保存/放弃/取消入口、普通批量导出冲突预检与 Zarr 目录保护（此前已实现并有回归）。

仍待关闭的 4 类事项：

1. **申请信息与权属**：软件全称、对外版本号、权利人/申请人、开发完成日期、首次发表情况与权属关系均待确认（[`software-copyright-freeze.md`](software-copyright-freeze.md) 全部标为“待定”）。
2. **高级鱼群模块来源**：`src/core/shoal_extraction.py` 明示参考 Matecho `EchoGroupExtraction.m`，需锁定上游版本、许可及具体使用方式，区分算法思想参考与代码改写并补齐相应授权或告知义务。
3. **第三方许可**：13 个直接依赖的分发义务核查（echopype Apache-2.0、PySide6/Qt LGPLv3 等）；仓库 MIT 声明不自动覆盖第三方组件。
4. **人工验收与鉴别材料**：1366×768、1920×1080、1920×1080@150% 缩放、中英文 320/360px 右栏的实际 Windows 验收，以及从验收快照按前后连续各 30 页取样的源程序与同版用户手册鉴别材料（[`user-guide.md`](user-guide.md)、[`test-manual.md`](test-manual.md) 需对齐同版）。

依据与参考：[`review-2026-11-30.md`](review-2026-11-30.md)、[`software-copyright-freeze.md`](software-copyright-freeze.md)。

## 8. 后续路线图（v2.0.x → v3.0）

- **近期（v2.0.x）**：按优先级修复 9 项 P1/P2；按需重新打包 v2.0.1+ 绿色版并运行 `--smoke-test`；补齐软著真机验收与前后 30 页源程序/手册材料。
- **中期**：同 RAW 同参数科研数值对标；335 RAW / 31.29 GiB 大批量分块处理与内存曲线；安装程序与全新 Windows 真机验证。
- **远期（v3.0）**：TS 模型反演（尚未开始，见 [`analysis-matecho-comparison.md`](analysis-matecho-comparison.md)）。
