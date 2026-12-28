# Echogram 2.0.1 发布说明

发布日期：2026-12-28

本版为针对 `v2.0.0` 发布后全面审查发现的 **P0 紧急修复补丁版**，修复了真实数据上会触发的深度坐标钳平、底线偏移符号反转、鱼群横向阈值单位错误以及导出覆盖损坏旧文件等问题。

## 下载与运行

- `Echogram-2.0.1-win64.zip`：Windows 10/11 64 位绿色版，解压后运行 `Echogram\Echogram.exe`，无需安装 Python。
- 校验文件：`Echogram-2.0.1-win64.zip.sha256`（PowerShell 可用 `certutil -hashfile Echogram-2.0.1-win64.zip SHA256` 核对）。
- 程序未做代码签名，首次运行时 Windows SmartScreen 可能会提示“未知发布者”，点“更多信息 → 仍要运行”即可。
- 使用说明见压缩包内 `Echogram\_internal\docs\user-guide.md`。

## 本版修复（P0）

- **R02 · 逐 ping 2D 垂直坐标与最长有效剖面**：`get_vertical_coords()`、`get_echo_range_1d()`、`bottom_depth_to_sample_indices()`、`DetectSeafloorWorker`、三种底线检测算法、鱼群提取（`echoview` 与 `advanced`）及网格叠加渲染不再盲目取第 0 ping 或把尾部 `NaN` 钳平为常数。在真实样本 `20250706SCSK-D20250706-T024009.raw`（第 0 ping 仅到 `20.998 m`、后续 ping 到 `100 m`）上，垂直坐标已恢复至 `99.998 m`，40–50 m 注入的强鱼群可完整检出（修复前为 `0` 像素）。
- **R01 · 统一真实水深 `depth` 基准**：分析区域裁剪、线段米深/采样索引转换、表底线转换与网格叠加统一优先使用真实水深 `depth`（无 `depth` 时回退 `echo_range`），与回声积分和 SED 保持一致。
- **A01 · 统一底线 `offset_m` 符号**：`detect_bottom_enhanced` 与 `detect_bottom_afsc` 原为 `+ offset_m`（将底线压入海底），现已与 `detect_bottom_basic` 统一为 `- offset_m`（向上抬离海底盲区）；`detect_bottom_basic` 也改为逐 ping 2D 查找，无阈值命中返回 `NaN`。
- **R08 · 增强底线异常跳变剔除**：`detect_bottom_enhanced` 中相关性验证判定为无效（`relevance = 0`）的异常底点不再透传给下游，而是置为 `NaN` 并从后续验证窗口中排除。
- **R06 · 鱼群检测横向单位修复与只读保护**：`detect_schools` 将 `jdim` 由 `ping_time.astype(float)`（受 `datetime64[ns]` 精度影响导致阈值失效）改为 ping 序号，与界面参数单位一致；`_build_edge_coords` 支持非均匀采样；纵坐标降序时改用浅副本并显式对齐坐标翻转，不再原地修改原始 `Sv` / `Sv_corrected`。
- **R03 · 原子导出与 GUI 异常保护**：netCDF、CSV（Sv/鱼群/密度）、Excel 和 Zarr 均改为先写同目录临时路径再替换，写入失败保留旧文件并清理临时文件（Zarr 覆盖失败自动回滚）；GUI 批量导出与鱼群导出均捕获异常并弹窗/写入消息面板，不再静默失败或误报成功。

## 验证情况

- 默认测试套件：370 passed、41 skipped（退出码 0）。
- 完整真实 RAW 测试套件（`--run-real-data`）：410 passed、1 skipped（唯一跳过项缺少额外的 `D:/data/test/raw` 目录；退出码 0）。
- `ruff check src tests scripts`、`compileall -q src tests scripts`、`git diff --check` 全部通过。
- 真实样本核验：垂直坐标最大深度恢复至 `99.998 m`，40–50 m 注入鱼群检出 `175,000` 像素（修复前 `0`）。
- 打包产物在本机通过 GUI 启动响应检查及 `Echogram.exe --smoke-test` 真实 EK80 RAW 自检（报告同时记录 `bottom_depth` 有效点数与最大深度）。

## 仍待后续版本处理（P1/P2 与已知限制）

- **P1/P2 待修项**：多通道 `.ep` 重开仅标记活动通道过期（R04）；后台积分/检测期间编辑底线缺乏输入修订号校验（R05）；鱼群/摘要仍在 dB 域平均（R07）；SED PLDL 脉宽被阈值截断（R09）与网格未对齐表线（R10）；多频 ABC 将全缺测 ping 计为 0（R11）；“更新底线”按钮未同步 `line_manager`（A02）；多频弹窗频率单位显示为 `MHz`（A03）；预设默认名称缺失翻译键与部分硬编码中文提示（R12）。
- 尚未用同一份 RAW 与商业软件（如 Echoview）完成逐项积分数值对照；尚未在全新无 Python 的 Windows 机器上验证绿色版全功能；暂无安装程序；高级鱼群提取模块的 Matecho 来源与许可核对仍在进行中。

## 第三方组件

本软件以 MIT 许可发布。所用第三方组件按各自的许可分发，主要包括 echopype（Apache-2.0）和 PySide6/Qt（LGPLv3）。完整依赖见 `pyproject.toml`。
