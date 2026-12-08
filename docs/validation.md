# 验证与证据边界

离线验证检查工具的控制逻辑、文件协议与部署行为；实机验证检查这些逻辑是否正确映射到当前 SF6。两者分别记录，离线通过不能替代游戏兼容性验证。

实验计时按脚本记录的战斗更新计帧，每轮从第 1 帧起算。

## 2026-12-08 共享时间线实测

双方均为现代英格丽德。在同一条时间线上，第 9 帧让双方按不同键，第 10–11 帧仅一侧保持，第 12–14 帧双方分别按自身前方，第 15–20 帧双方松开。交换按键及保持方后再做一轮。最终部署上两轮共 40 帧，双方回调计数均为正，写入值与战斗按键和开关回读逐帧吻合。P1 朝右、P2 朝左时，同一“前”分别回读为屏幕右和左。[首轮](../artifacts/shared-1796706764158/sequence-f7c7d1e61a/trace.json) · [交换后逐帧摘要](../artifacts/shared-1796706764158/shared-summary.md)

旧格式运行 13 帧，P1 的脚本写入计数全为零。另一次双侧按住下方向，计划 1200 帧，在记录 30 帧时主动停止；释放控制后，随后 12 帧双方输入和写入计数均为零。本轮采用后台自动测试，真人同时操作手柄的透传留待人工验证。[单侧序列](../artifacts/shared-1796706764158/sequence-72804b4dc7/trace.json) · [中断回执](../artifacts/shared-1796706764158/interrupt-34b7f75436/receipt.json)

早期部署的一次 30 帧试验在第 29 帧出现 P2 写入中立、战斗方向回读为右的差异，原因未定位。最终实现将双侧回调缺失或读数不符作为失败，保留出错帧并释放输入。两种失败路径通过离线适配器复现。[原始差异](../artifacts/shared-1796706764158/sequence-c1483fa275/trace.json)

## 当前最小验收目标

2026-12-02 用户明确以下目标。验收入口为已启动并进入离线训练的 SF6，实验默认控制 P2。当前交付只通过部分基础路径，尚未通过这组完整验收。

### 硬性前提：不占用桌面操作

日常实验中的控制启用、状态读取、输入执行、结果获取和角色／控制类型切换，必须由本地命令与游戏内脚本完成。使用 Computer Use、截图识别或系统键鼠输入驱动菜单完成这些步骤，不能计为通过；不以自动激活游戏窗口、移动鼠标或发送系统键盘输入作为替代方案。

验收时用户将焦点留在其他应用并正常使用键鼠，游戏内实验仍须推进、结束并产生完整结果，桌面输入不能混入 AI 控制的 P2。不调用 Computer Use 与游戏能在后台运行是两项不同条件；失焦后的模拟暂停、节流或回调停止必须实测，不能通过不断抢回前台解决。最小化状态另行验证，不以失焦通过推定最小化可用。

此前控制模式复验曾临时允许 Computer Use 确认画面结果。此类辅助观察单独记录，不能用来执行切换、恢复状态或补足脚本回读能力。自动启停与入训练开发及验收全过程未使用 Computer Use。

### 四个最小场景

| 场景 | 操作与通过条件 | 当前差距 |
|---|---|---|
| 输入与方向回读 | 发送包含方向、按下、保持和释放的序列，回读计划输入及游戏实际输入。在左右两种朝向下逐帧核对绝对方向、角色朝向和相对前后方向 | 双侧位移已确认原生 left=4/right=8、`rl_dir=true` 朝右。公开位与原生位转换修复已重启加载，左朝向初步回读通过，右朝向端到端仍待复验 |
| AI 构造序列与招式结果 | 一次提交完整序列，返回实际动作和首次观察到目标动作的帧号，并保留输入和动作时间线。成功、其他动作、观察窗口内未出现目标动作和数据不足须能区分 | 两个朝向均在第 7 帧首次观察到角色 32 切入动作 612，回读 `triggered`。其他招式、同 ID 再启动和完整回调时钟语义仍待校准 |
| 无人值守切角色与控制类型 | 从一致的离线训练状态改变 P2 配置，返回训练后继续运行输入实验 | 已后台实测英格丽德现代 → 英格丽德经典 → 隆经典 → 英格丽德现代，核对双侧 HUD、战斗状态、P1 配置与返回后的输入行为。见[角色与控制模式往返](#角色与控制模式往返) |
| 报告所需数据 | 导出可供程序和 skill 读取的数据：版本与源码身份、实际角色和控制类型、初始条件、计划／实际输入、朝向、动作事件、时间依据、终止原因、数据缺项及证据定位；调用方声明与游戏实际读取值分开保存 | 已有 JSON 轨迹、状态和诊断，源码已补基线、动作事件及可读时的控制类型；环境信息与初始设置采集仍不完整。系统负责数据能力，报告结构、叙述和流程模板交由 skill |

相对方向同时用于构造输入和回读解释。序列显式选择固定初始朝向或跟随执行时朝向，策略写入轨迹；具体字段见[方向协议](protocol.md#sequence-directions)。原始按键位、当前控制类型下的按键含义和招式名称分别记录，不能把现代操作的原始输入直接按经典操作解释。

“序列执行完成”只说明调度结束；“目标动作启动”属于行为结果。游戏内部是否匹配了指令、为何没有执行，需要对应内部数据才能判断。最小场景以实际动作结果为依据；未读取内部识别状态时，不把资源不足、动作限制或取消条件导致的未出招报告成“指令识别失败”。

角色切换属于批次准备阶段。默认变更 P2，未请求变更的 P1 角色／控制配置须回读确认；训练重载可能影响双方位置、资源和战斗对象，不承诺 P1 战斗过程连续不受影响。当前实验停止与新角色就绪之间的边界必须可观测。

### 基础能力修复与待验收项

- 本地 `control` 启用／停用命令已通过后台启用、执行、停止和关闭测试，共用原有清理入口。
- 原生 JSON 的空表可能写成 `null`。`report.py` 已将显式空 `samples`、`metadata`、`diagnostics` 按各自空容器读取，保持缺失样本字段和错误容器类型的校验；原来报错的 `live_basic_light_01.json` 已能生成摘要。
- `live_basic_release_01` 中曾出现输入归零后 `applied_input_callbacks` 仍为 1。修复后后台释放回读的 15 个样本均为 0，未继承上次注入计数。

失焦后台采样和序列执行已经通过；采样期间 P1 输入全为 0。主动桌面打字压力与 P1 同时操作尚未单独验收，最小化状态也未测试。各项执行证据见下方[无人值守验证记录](#2026-12-02-无桌面操作验证与原生接口探测)。

### 后续目标

| 目标 | 验收方向 |
|---|---|
| 长连段 | 执行完整输入并回读各段动作、接触结果和中断位置；覆盖命中停顿、取消与重复试验，不能仅以长序列成功发送为通过 |
| 行为层与表现层研究 | 导出判定框几何与时刻、碰撞／命中事件、角色和招式内部状态、动作逻辑数据及动画状态；区分静态定义与每次运行的实际状态，记录可访问字段及版本来源 |
| 更快响应 | 分别测量命令接收、开始执行、完成及结果可读的耗时和波动；帧内执行继续留在游戏侧，避免逐帧等待 AI。性能目标值后续根据实测确定 |

## 离线验证

从仓库根执行：

```powershell
python -m pip install --target .deps/python -r requirements-test.txt
python -m unittest discover -s tests -v
python scripts/lab.py demo --output-dir artifacts/demo
```

测试使用临时目录、假游戏对象及 Lua 测试运行环境，不启动 SF6，不操作真实游戏目录。检查范围包括协议输入、命令去重、P2 控制释放、上下文丢失、录制槽容量约束，以及部署备份和撤销冲突。以实际测试输出为准；某项运行环境不可用时应明确列为跳过，不能计入通过。Demo 验证 Lua 命令状态机的调用路径，不验证 REFramework hook 或 SF6 对象结构。

## 2026-12-02 自动启停与训练入场验收

本轮完成 Windows 进程管理与游戏内部入训练流程。Steam 已登录，SF6 build `25071972`、EXE `1.0.0.34`；全过程未使用 Computer Use、截图识别、系统键鼠输入或窗口激活。最终测试后 SF6 已退出，进程数量回读为 0。

正常路线为：Steam 启动与新 ID 桥接握手 → 标题原生确认 → 游戏正常登录和资源初始化 → Fighting Ground → Practice / Training → 控制器 0 保留在 P1 → 确认当前场景 → 按 TeamId 确认双方当前角色与设置 → 核对训练就绪和双方配置 → 六条只读战斗样本。P2 输入控制保持关闭，后续实验另行启用。

| 检查 | 实际结果 | 证据 |
|---|---|---|
| 全套离线测试 | 204 项通过，无失败或跳过；覆盖进程身份/退出竞态、超时不启动、入场互斥/取消、原生异常留证、菜单状态准入和双方独立确认 | [unittest.txt](../artifacts/lifecycle-final/unittest.txt) |
| LuaLS | 11 文件，Warning 及以上 0 问题 | [diagnostics.json](../artifacts/lifecycle-final/luals/diagnostics.json) |
| 最终版本第一次启动/入训练 | 新进程握手 13.46 秒；入训练及采样 68.95 秒，完成 | [start_1.json](../artifacts/lifecycle-final/start_1.json)、[train_1.json](../artifacts/lifecycle-final/train_1.json) |
| 最终版本关闭/重开/再入训练 | 旧进程退出并取得不同的新进程身份，重开握手 16.95 秒；入训练及采样 69.36 秒，完成 | [restart_2.json](../artifacts/lifecycle-final/restart_2.json)、[train_2.json](../artifacts/lifecycle-final/train_2.json) |
| 已在训练时再次请求 | 0.81 秒完成；没有菜单动作，仍完成配置核对与六条采样 | [already_training.json](../artifacts/lifecycle-final/already_training.json) |
| 最终关闭 | 正常关闭后确认进程退出，耗时 4.28 秒 | [final_stop.json](../artifacts/lifecycle-final/final_stop.json) |
| 部署与数据保留 | 9/9 工作区源码、部署清单、游戏副本哈希一致；原有 98 个实验文件未变，`command.json` 为预期运行变动；固定依赖与参考源码校验通过 | [deployment-check.json](../artifacts/lifecycle-final/deployment-check.json) |

最终两轮使用相同 Lua 源码及依赖锁，双方配置回读一致：均为角色 ID 32（Ingrid）、Modern；P1 服装 2 / 颜色 5，P2 服装 2 / 颜色 0。菜单、训练描述符、流程描述符与实际角色/控制类型通过现有完整核对。三次最终入场请求各得到 6 条 `data_quality=complete` 样本，回调计数推进；这些是未标定的战斗回调样本，不称为精确六个模拟帧。汇总与原始轨迹入口见 [live-summary.json](../artifacts/lifecycle-final/live-summary.json)。

上述启动、重启、入场和停止期间的前台归属采样全部显示 SF6 不在前台。此轮为无人值守测试，没有新增人工持续打字压力、P1 同时输入或最小化测试，不扩大这些场景的既有验收范围。正常路线在日志修正前还成功一次，耗时 69.14 秒；该次不计入“最终相同版本两轮”的统计。

开发中排除了以下实机不兼容路线，并保留日志供后续定位：

- 标题通用 `UIAgent.InputDecide` 无跳转；改为探针确认的 `UIFlowTitle.FlowMain.Wait.EventDecide(false)`。
- `TrySetCurrentFocus` 在初始化和稳定菜单状态均抛出原生异常；最终代码不再调用，改为原生 Tab / 下方向事件，逐步回读分类与模式后确认。见 [原生异常日志](../artifacts/lifecycle-development/main-focus-reframework.log)。
- 场景标题和交互菜单是不同句柄；按实际 `StageSelect.Show` 定位。选人以 `TeamId` 区分双方，队内 `PlayerIndex` 可同为 0。
- 修复正常退出过程中身份字段消失的竞态；修复重启总超时后仍启动新进程的问题。原生调用异常现会保留当轮动作、状态与错误，不重复调用。

本轮没有再次修改或验证训练中的角色/控制模式切换；其部分更新问题仍按[重置应用复验](#2026-12-02-重置应用复验)记录。首次启动协议、更新提示、登录异常和其他未识别界面没有实机覆盖；入场超时会保留最后阶段，不自动确认弹窗或进入重开循环。

## 2026-12-01 离线验收记录

| 检查 | 实际结果 | 本机证据 |
|---|---|---|
| 自动化测试 | 52 项通过，0 失败、0 跳过；含 Python 控制、Lua 状态机与 SDK 替身、依赖和部署测试 | [unittest.txt](../artifacts/validation/unittest.txt) |
| Python 编译检查 | `compileall` 通过 | 当次命令输出 |
| 固定依赖校验 | 3 份原始下载和 1 个解压 DLL 的 SHA-256 全部通过 | `deps verify` 输出；预期哈希见[依赖锁](../dependency-lock.json) |
| 离线 Demo | 真实 Lua 状态机运行；4 条样本；P1 假对象不变，P2 输入结束后释放 | [summary.json](../artifacts/demo/run_9aad78b0e346/summary.json)、[report.md](../artifacts/demo/run_9aad78b0e346/report.md) |
| 完整部署包演练 | 实际固定 DLL 与脚本共 8 文件，在临时假游戏目录完成计划、安装、状态检查和撤销；原文件逐字节恢复，其他文件保留 | [package-smoke.json](../artifacts/validation/package-smoke.json) |

部署演练只复制文件，没有执行 DLL；游戏进程检查使用实际 Windows `tasklist`，未用替身绕过。首次进程查询因沙箱拒绝而未完成，该次不计为通过；随后在允许进程查询的环境完成相同临时目录演练。

以上生成产物位于忽略目录 `artifacts/`，供本机复核，不随源码提交。该次离线验收未启动、部署或注入真实 SF6；游戏兼容性、输入时序和机制数据尚未验证。

## 2026-12-02 Lua 规范整理回归

- 运行脚本、Lua 测试替身与 Python 内嵌 Lua 已按[编写规范](coding-style.md)整理；SDK 反射名、JSON 字段和实验行为保持不变。
- 现有 52 项离线测试全部通过，0 失败、0 跳过，结果见 [style-regression.txt](../artifacts/validation/style-regression.txt)。
- 本机 LuaLS 3.19.1 在 Warning 及以上级别检查 10 个 Lua 文件，未发现问题，结果见 [diagnostics.json](../artifacts/luals-style/diagnostics.json)。这项检查覆盖语法与注解，不代表已验证游戏接口。
- `annotations/` 仅供编辑器使用，位于部署源目录之外；本轮未部署或运行真实 SF6。

## 2026-12-02 审查修复回归

| 检查 | 实际结果 | 本机证据 |
|---|---|---|
| 全套离线测试 | 87 项通过，0 失败、0 跳过；本轮新增 35 项 | [unittest.txt](../artifacts/review-fixes/unittest.txt) |
| LuaLS 3.19.1 | 10 个 Lua 文件，Warning 及以上 0 问题 | [diagnostics.json](../artifacts/review-fixes/luals/diagnostics.json) |
| Python 编译检查 | `compileall` 通过；新增测试也在全套测试中加载执行 | 当次命令输出 |
| 离线 Demo | 4 条样本，输入 `16, 16, 0, 0`；P1 假对象不变、P2 输入释放，报告显示数据质量 | [summary.json](../artifacts/review-fixes/demo/run_f17e0d0f0de9/summary.json)、[report.md](../artifacts/review-fixes/demo/run_f17e0d0f0de9/report.md) |

新增回归覆盖以下已复现路径：

- 回执写入恢复后补发结果且不重复执行；一条回执写失败不阻止其他回执补发。
- 启动恢复旧非终态和损坏回执，包括命令邮箱已被后续状态查询覆盖的实验；备份失败保留损坏原文，启动读取失败后仍不执行旧命令。
- 正常关闭只清理一次，输入释放失败后仍尝试停止回放，清理错误写入结果。
- 原生槽和训练刷新标志正确处理 `true/false/0/1`，未知值在修改游戏对象前拒绝。
- 字段读取错误保留诊断，轨迹按字段汇总首次错误；零样本或任一玩家无测量不会标为完整。
- 正常未结束的序列周期在前置、输入后置、采样后置回调中共读取 3 次上下文，跨回调场景变化仍被识别。
- Python 发布后读取或发布锁清理失败报告 `unknown`；命令完整校验只在提交处执行一次，Lua 接收端独立校验。

验证使用真实 Lua 核心与存储代码、Python 文件桥及 SDK 替身。Demo 证据仍为 `mock`；本轮未部署、注入或运行真实 SF6。

## 2026-12-02 首次本机部署验证

用户授权检查真实游戏部署，未部署时运行安装脚本。安装前确认无本工具清单、无 `dinput8.dll` 和 `reframework/`；游戏版本为 EXE `1.0.0.34`、Steam build `25071972`。

- `deps verify`：3 份原始下载和解压 DLL 校验通过。
- `deploy plan`：8 个文件全部为新增，创建 3 个实验数据目录。
- `deploy install`：实际执行成功，清单状态为 `installed`。沙箱中的 `tasklist` 查询曾被拒绝；安装在获准环境中完成，脚本正常执行游戏进程检查。
- `deploy status`：8 项 `matches` 全为 `true`；另逐项比较部署文件、当前源码及清单 SHA-256，全部一致，3 个目录均存在。

本机清单位于 `.local/deployments/4a224864e7efbe4b111c/manifest.json`，核验产物见 [verification.json](../artifacts/deployment-live/verification.json)。此次没有覆盖原文件，因此没有生成原文件备份。安装保留用于下一步游戏内测试；本次未在真实目录执行撤销，也未启动或注入游戏。

## 2026-12-02 首轮训练场基本测试

环境：EXE `1.0.0.34`、Steam build `25071972`，REFramework `v1.5.9.1+525-22c713ce`；双方英格丽德（角色 ID `32`）、现代操作，训练场右侧近距离，P1 测试期间保持中立。基线样本双方血量 `10000`、Drive `60000`，坐标原始值分别为 `45547520`、`50135040`，Y 为 `0`。工具仓库尚无提交，源文件及证据哈希保存在 [summary.json](../artifacts/live-basic/summary.json)，依赖版本以[锁文件](../dependency-lock.json)为准。

首轮加载暴露两处真实差异：缺失文件的 `fs.read` 返回空字符串；离线训练的网络 `GameMode` 为 `0/NONE`。前者改为结合精确路径枚举区分缺失与零字节回执，后者改为读取实际训练流程类型，并保留网络模式、训练数据和控件检查。两处均先复现、后修复，新增离线回归覆盖。

本轮通过 ScriptRunner 加载工作区生成的 `validate_fixes.lua`，仅在当时的 Lua 状态替换 `Storage.read_response` 和 `GameAdapter.context`。测试时没有替换游戏目录中的部署文件，临时修复不跨脚本重置或游戏重启保留。后续正式副本更新单独记录于下节，不改变本轮使用临时补丁的证据来源。

| 检查 | 实际结果 | 本机证据 |
|---|---|---|
| 脚本与桥接 | Lua 已加载；战斗、输入及角色 hook 均为 true；状态查询完成，识别 `app.battle.TrainingFlowMap` | `bridge/responses/live_basic_status_02.json` |
| 只读采样 | 连续 120 个样本字段完整；双方输入为 0 | `bridge/traces/live_basic_observe_01.json` |
| 默认关闭控制 | 未启用时拒绝输入命令 | `bridge/responses/live_basic_disabled_01.json` |
| P2 下蹲与释放 | 三次均为按住下方向 12 帧、松开 18 帧（mask 2、0）。P1 输入与开关字段全为 0，下蹲动作帧原始值在相邻记录间增加 65536 | `bridge/traces/live_basic_crouch_01.json` 至 `03.json` |
| P2 单次轻攻击 | 中立 3 帧、按轻攻击 1 帧（mask 16）、松开 50 帧。P2 切入动作 612，P1 血量由 10000 变 9700，后由训练功能恢复。P1 输入始终为 0 | `bridge/traces/live_basic_light_01.json` |
| 命中停顿观察 | 第 8–17 个样本的 P2 动作帧原始值保持 262144，hit_stop 从 9 降至 0；采样回调继续推进 | 同上；这只是本次命中轨迹，不能把回调数直接当作推进的动作帧数 |
| 原生录制槽导出 | 槽 0 容量 3600、有效输入 76 项；没有导入或播放，没有修改原预设 | `bridge/responses/live_basic_export_01.json` |
| 防御参数读写 | 原值 2 → 3 → 2，修改与恢复回执一致；尚未核对菜单显示或实际防御行为 | `bridge/responses/live_basic_guard_set_01.json`、`live_basic_guard_restore_01.json` |
| 运行中停止 | 计划记录 3600 帧，实际记录了 240 帧，回执为 interrupted。后续只读的 12 帧中 P2 输入和开关均为 0，无清理错误 | `bridge/traces/live_basic_interrupt_01.json`、`live_basic_release_01.json` |
| 测试收尾 | 无活动实验，P2 控制关闭；未注入 P1 输入 | `bridge/responses/live_basic_final_status.json` |
| 修复回归 | 89 项离线测试全部通过，0 跳过；LuaLS 检查 10 个文件，Warning 及以上 0 问题 | [unittest.txt](../artifacts/live-basic/unittest.txt)、[diagnostics.json](../artifacts/live-basic/luals/diagnostics.json) |

表内路径相对 `artifacts/live-basic/`，原始游戏桥文件已复制保留。运行 `python artifacts/live-basic/check_evidence.py` 可复核本轮输入、释放、伤害与回执断言；已运行通过。下蹲重复仅验证输入时序，不代表固定初始条件下的招式机制重复试验。

## 2026-12-02 修复版本正式部署更新

用户退出 SF6 后，按现有部署清单完成真实目录 `rollback`、`plan`、`install` 和 `status`；安装、撤销均执行游戏进程检查，未启动游戏。

- 更新前确认源码的 5 个 Lua 文件哈希与首轮实测记录一致，固定依赖校验通过；旧部署 8 文件与旧清单一致。
- 内容变化仅为 `game.lua` 的训练流程识别和 `storage.lua` 的缺失回执判断；按完整部署包重新安装 8 文件。
- 新部署状态为 `installed`，8 项 `matches` 全为 `true`；独立比较源码、实际副本、清单 SHA-256 全部一致，3 个数据目录均存在。
- 更新前后核对的 27 个非部署文件，包括实验数据及配置、日志，哈希全部不变。临时验证脚本没有部署到 `autorun`。
- 本地独立仓库工作树保存正式修复源码及文档；当前仍无 Git 提交、无远程仓库，本次没有暂存、提交或推送。

新事务为 `af096a990970462bad67264dcd7c7863`，旧事务为 `4ef56dcf0f454c769662f10a54d5e7a9`。本机证据见 [verification.json](../artifacts/deployment-fixes/verification.json)，更新前清单及保留文件哈希见 [before.json](../artifacts/deployment-fixes/before.json)。本次只更新部署副本及文档，没有修改上一轮通过 89 项测试的运行代码；新的正常启动加载仍待用户启动游戏后验证。

## 2026-12-02 无桌面操作验证与原生接口探测

本轮全部通过本地命令、游戏内 Lua 和文件结果推进，未调用 Computer Use、截图或系统输入。游戏版本及依赖沿用首轮记录。

| 检查 | 实际结果 | 本机证据 |
|---|---|---|
| 正式修复冷启动 | 直接启动正式部署副本后，状态命令完成，识别离线训练流程，必需 hook 可用，控制默认关闭 | 游戏桥中的 `responses/unattended_status_01.json` |
| 失焦后台采样 | 600 个完整样本约 10.117 秒完成，回调跨度 599；P2 输入全为 0，动作帧变化，全部前台窗口采样均不属于 SF6 | [background.json](../artifacts/unattended/background.json) |
| 实机轨迹摘要 | 修复显式 `null` 后，原始轻攻击轨迹摘要成功；新增空容器和非法类型回归，全套 91 项测试通过 | [live_basic_light_01.md](../artifacts/report-null-fix/live_basic_light_01.md)；当次测试输出 |
| 只读探针部署 | 游戏退出后通过 `rollback`、`install` 更新为 9 文件，源码／副本／清单哈希一致，28 个非部署文件保持原样 | [deployment.json](../artifacts/native-probe/deployment.json) |
| 原生切换接口探测 | 读取 24 个类型和 8 个对象，确认 `SetFighter`、`RequestTrainingFlow`、`GetFighterDesc` 等方法签名；尚未调用切换方法 | [native_setup_probe.json](../artifacts/native-probe/native_setup_probe.json) |

失焦验证只使用 `GetForegroundWindow`、`GetWindowThreadProcessId` 查询前台窗口归属，不改变焦点；原始轨迹和前台采样同存于 `background.json`。本次没有注入序列，后台输入隔离与最小化运行仍未验收。

探针属于临时接口校准脚本。首次采集时流程仍在切换，训练管理器尚未就绪、选择数据中的角色 ID 为 `-1`；这些实例值不能用于确认训练中的角色配置。元数据证明方法存在，角色／控制类型切换须等训练就绪后继续核对对象，再验证完整调用与实际角色回读。

随后完成的源码更新包括本地控制命令、三种方向策略、目标动作结果、可选控制类型读取，以及等待训练就绪的扩展只读探针。集成后全套 103 项离线测试通过；新增 12 项覆盖命令契约、关闭清理、P1 保留、相对方向策略、目标动作基线与缺项、同 ID 帧回绕和清理失败。LuaLS 对 11 个文件检查，Warning 及以上 0 问题；两项结果见当次命令输出，LuaLS 运行日志保存在 `artifacts/unattended/luals/`。

用户退出游戏后，上述新能力与扩展探针已按清单重新部署，事务为 `f5f5c17093324467bcaa151ecd90d557`。9 个文件的源码／副本／清单哈希全部一致，30 个非部署文件保持不变；见 [deployment.json](../artifacts/unattended/deployment.json) 与 [deployment-before.json](../artifacts/unattended/deployment-before.json)。该包的后续后台实测见下节，前一次探针的过渡阶段采集结论保持原样。

## 2026-12-02 后台输入与双向校准

保持 SF6 在后台，全部操作通过文件桥完成。没有激活游戏窗口、系统按键或 Computer Use 调用。

| 检查 | 实际结果 | 本机证据 |
|---|---|---|
| 后台实验流程 | 状态、启用控制、采样、连续输入、停止、关闭控制均完成；全部前台归属样本均非 SF6，P1 输入始终为 0 | [inputs_abe90b6786.json](../artifacts/unattended/inputs_abe90b6786.json) |
| 释放回读 | 结束后的 15 个只读样本中 P2 输入及 `applied_input_callbacks` 均为 0 | 同上 `release_readback` |
| 双侧方向校准 | P2 跨过 P1 后 `rl_dir` 从 false 变 true；两侧原生 mask 4 均令 X 减小，mask 8 均令 X 增大 | [direction_82daf7b84e.json](../artifacts/unattended/direction_82daf7b84e.json) |
| 目标动作 | 两个朝向均先中立 6 帧、按轻攻击 1 帧、松开 89 帧。第 7 帧首次观察到角色 32 切入目标动作 612，两次均返回 `triggered` | [direction_8e43bc70c3.json](../artifacts/unattended/direction_8e43bc70c3.json)、[direction_82daf7b84e.json](../artifacts/unattended/direction_82daf7b84e.json) 的 `target_light` |
| 训练就绪接口探针 | 读取 37 个类型、10 个对象，取得选择配置、战斗描述符及 `ChangeFighter`、`ChangeControlType`、`Apply` 签名；未调用切换 | [native_setup_ready.json](../artifacts/native-probe/native_setup_ready.json) |

独立断言汇总了本轮输入与校准的 13 条轨迹、894 个样本：前台归属采样全部非 SF6，P1 输入全为 0，释放回读与双朝向目标动作断言通过，见 [live-summary.json](../artifacts/unattended/live-summary.json)。右朝向目标动作的独立原始轨迹与报告示例见 [target-light-right.json](../artifacts/unattended/target-light-right.json)、[target-light-right.md](../artifacts/unattended/target-light-right.md)。

第一次跨越尝试没有换边，仍保留为左朝向的方向与目标动作证据；第二次完成换边。旧部署将公开 mask 直接当作 `pl_input_new`，导致左右解释相反，因此不能将这些轨迹中的旧 `input_directions` 解释为校准通过。源码保留公开序列 right=4/left=8，在输入写入与状态解释边界交换左右位；原始输入字段及 `applied_mask` 保留游戏原生值。方向回归先复现失败、修复后通过，修正版本已部署，仍待重新启动后复验。

`setup` 候选路径在现有核心和原生适配器内实现：选择函数修改 P2，应用一次原生设置，再核对双方菜单、两份战斗描述符和实际角色／控制类型。转场、资源重载、初始化及刷新状态由上下文入口统一检查，原生快照复用；`setup` 结果未知时关闭控制，恢复就绪后才能重新启用。最终整仓 131 项离线测试通过，LuaLS 检查 10 个文件，Warning 及以上 0 问题，记录见 [final-tests.txt](../artifacts/unattended/final-tests.txt)、[final-luals.txt](../artifacts/unattended/final-luals.txt)。当前尚无角色切换成功的实机证据。

本轮收尾先收到 `stop` 与 `control=false` 的完成回执，确认无活动实验、控制关闭且无清理错误，再按用户授权核实可执行文件路径并结束 SF6 进程，进程退出等待成功；本轮不再启动游戏。回执见 [final stop](../artifacts/unattended/unattended_final_stop_20261202.json)、[final disable](../artifacts/unattended/unattended_final_disable_20261202.json)。

游戏退出后实际执行 `rollback` 撤销 9 文件旧包，再 `install` 安装 8 文件最终包，事务为 `6ec13e7a18794276be823050644f1cd3`。8 个文件的源码／副本／清单哈希全部一致，68 个非部署文件不变，临时探针已从游戏 `autorun` 移除；研究脚本与采集结果保留在 `artifacts/`。核验见 [final-deployment.json](../artifacts/unattended/final-deployment.json)、[final-deployment-before.json](../artifacts/unattended/final-deployment-before.json)。SF6 保持关闭，最终方向修复与切换代码尚未在重启后运行。

## 2026-12-02 重启复验与控制模式部分更新

重启后的状态确认正式方向转换和 `training_state` 检查已加载。左朝向下，公开右向位转换为原生 8，公开左向位转换为原生 4；相对前进使 P2 的 X 减少，相对后退使 X 增加，释放后输入及注入计数归零，P1 输入保持为 0。证据见 [inputs_8a97847d67.json](../artifacts/unattended/inputs_8a97847d67.json)。本轮前半段前台采样包含 SF6，不能把整轮当作后台验收；修正后的换边复验仍未完成。

`restart_setup_classic_01` 请求将 P2 从现代改为经典。1800 次等待后，菜单与 `FBattleMediator.GetCommandType` 均为 0，但两份战斗描述符仍为 1；原有完整判据没有通过，回执为 `unknown/setup_timeout`。用户提供的截图中双方 HUD 仍显示现代。此前仅依据配置和 getter 断言“切换实际生效”的结论已撤回；截图由用户主动提供，没有使用 Computer Use 读取游戏。

同一个原生按键 32 在请求前产生 `904 → 900`，请求后产生 `605`，证明输入行为发生变化，但不能代替完整模式切换验收。回执及后续行为证据见 [restart_setup_classic_01.json](../artifacts/restart-live/restart_setup_classic_01.json)、[restart_control_behavior_01.json](../artifacts/restart-live/restart_control_behavior_01.json)。P1 配置未变；本轮没有调用更换角色。

下一候选仅把 `TrainingManager.Apply` 的 `isReset` 从 false 改为 true，原有菜单、描述符、mediator 和 P1 保留判据不变。131 项离线测试通过，LuaLS 检查 10 文件无 Warning；见 [unittest.txt](../artifacts/restart-live/unittest.txt)、[luals.txt](../artifacts/restart-live/luals.txt)。用户退出后完成 8 文件部署，事务 `f642f27e271546ca88e441d28ebd58ad`；源码／副本／清单哈希一致，93 个非部署文件不变，见 [reset-apply-deployment.json](../artifacts/restart-live/reset-apply-deployment.json)。用户随后要求稍后再验：本版本尚未实测，等待通知后继续模式完整切换与角色切换。

## 2026-12-02 重置应用复验

本轮从双方角色 32、控制类型 1 的一致基线开始，部署与源码 `native.lua` 的 SHA-256 均为 `3aff30c2df38a744c94530c334b697562c3afcab1f4618842ef913a56455e9dc`。通过文件桥接启用 P2 控制后提交 `setup {"control_type":0}`；等待约 30.99 秒、1800 次轮询后返回 `unknown/setup_timeout`。P2 菜单与 mediator 为 0，两份描述符仍为 1，P1 完整配置与基线一致；控制自动关闭。证据见 [reset_verify_classic_e5d0879e.json](../artifacts/reset-verify/reset_verify_classic_e5d0879e.json)。因此，仅将 `Apply` 参数改为 true 没有解决完整模式切换。

重新启用控制后提交 `setup {"character_id":1}`，约 0.16 秒返回 `failed`，原因为 `menu, battle descriptors and actual player state disagree`。请求在准备阶段被拒绝，没有调用原生 `ChangeFighter`，不能据此判断该原生方法能否完成换人；见 [reset_verify_ryu_631a6962.json](../artifacts/reset-verify/reset_verify_ryu_631a6962.json)。随后关闭控制成功，未产生清理错误；见 [reset_verify_disable_3c30c855.json](../artifacts/reset-verify/reset_verify_disable_3c30c855.json)。当前桥接不能恢复这次部分更新后的状态，需要重新进入训练以准备独立换人试验；该人工准备不计作系统恢复能力。

上述命令的前台归属采样均为非 SF6；通过文件桥接完成全部执行和数据回读。辅助 Computer Use 只尝试读取确认画面及一次窗口激活，没有发送按键、点击菜单或执行切换；捕获仅返回黑图，激活报 `failed to activate captured window`，因此本轮没有有效的 HUD 观察证据。不能把上一轮用户截图当成本轮画面结果。

## 角色与控制模式往返

2026-12-02，Steam build `25071972`。旧版从一致基线要求 P2 换隆时，`TrainingManager.Apply` 抛出 `System.IndexOutOfRangeException`，游戏退出。仅用选人页重新确认角色能够换人，但该页的 P2 控制类型可能与训练实际使用的模式不同。现在由训练菜单提交 P2 模式，专门应用 `tf_SelectMenu` 的角色选择请求，由游戏走完选人和战斗重建。[旧版回执](../artifacts/setup-switch/switch_old_ryu_6778624a.json)

最终部署在普通大小、失焦的 SF6 窗口中完成下表。每个切换均核对训练菜单、两份战斗描述符、实际角色与控制类型、双侧 HUD 图标，以及恢复推进的战斗回调。各轮 P1 均为现代英格丽德，角色、服装、颜色及控制器归属和初始记录一致。全部切换与输入命令的前台归属采样均为非 SF6。[核验汇总及原始回执索引](../artifacts/setup-switch/verified.json)

| P2 配置 | 独立行为或画面证据 |
|---|---|
| 现代英格丽德 | 输入位 32 保持两次采样，产生动作 `904 → 900` |
| 经典英格丽德 | 相同输入产生 `605`，HUD 显示「经」。[仅游戏名牌的视觉对照](../artifacts/setup-switch/s6-ingrid-classic-hud.png) |
| 经典隆 | P2 角色 ID 为 1，HUD 显示隆和「经」。[游戏名牌](../artifacts/setup-switch/s6-ryu-classic-hud.png) |
| 恢复现代英格丽德 | P2 角色 32、模式 1、服装 2、颜色 0，完整双方快照恢复到调试前配置，同一输入再次产生 `904 → 900` |

HUD 内部在 `BattleHud_InputTypeIcon` 的两侧文本中使用 `<TYPEICON n>` 表示经典、`<TYPEICON c>` 表示现代。截图只用于单独验证图标含义。切换、输入执行和完成判定均使用本机文件桥与原生接口。4 条输入轨迹各有 92 个样本，P1 输入均为 0。206 项离线测试通过，LuaLS 检查 11 个文件无 Warning；9 个部署文件的源码、清单和游戏副本 SHA-256 一致。[测试输出](../artifacts/setup-switch/final-unittest.txt)、[LuaLS](../artifacts/setup-switch/luals.txt)

当前战斗恢复与下次启动记住的选择需分别核对。本轮首次冷启动检查仍载入隆。恢复原配置后又从训练进入原生选人页，沿用游戏选中的两人重新确认。再从 Steam 重启并按默认选项进入训练，双方完整配置与调试前逐项相同，取得 6 个战斗样本。随后正常关闭 SF6，进程数为 0。[冷启动配置](../artifacts/setup-switch/preferences-train.json)、[退出回执](../artifacts/setup-switch/preferences-final-stop.json)

当前战斗恢复与下次启动记住的选择需分别核对。本轮首次冷启动检查仍载入隆。恢复原配置后又从训练进入原生选人页，沿用游戏选中的两人重新确认。再从 Steam 重启并按默认选项进入训练，双方完整配置与调试前逐项相同，取得 6 个战斗样本。随后正常关闭 SF6，进程数为 0。[冷启动配置](../artifacts/setup-switch/preferences-train.json)、[退出回执](../artifacts/setup-switch/preferences-final-stop.json)

## 实机验收清单与剩余覆盖

下表保留接口兼容性与异常路径检查；整体交付是否达标以[当前最小验收目标](#当前最小验收目标)为准。涉及人工准备或面板核对的历史步骤只用于兼容性研究，不替代无人值守流程验收。

已覆盖部署撤销重装、正常启动、后台采样、短序列、双侧原生方向、目标动作以及 P2 角色与控制模式往返。剩余检查包括右朝向修复的端到端复验、主动桌面输入与 P1 同时操作、暂停／暗转／掉帧、原生槽导入与回放、防御菜单及实际行为，以及离开训练或重置脚本。

| 步骤 | 操作 | 通过条件 |
|---|---|---|
| 1. 加载 | 游戏关闭时安装，启动后查看脚本状态与日志 | Lua 可加载，必需字段解析明确，无静默错误 |
| 2. 只读状态 | 保持控制关闭，手动走、蹲、跳、出拳及命中 | P1/P2 归属正确，坐标、动作和资源变化与游戏一致；字段缺失明确报告 |
| 3. 时序校准 | 分别观察正常、命中 hitstop、暗转、暂停、恢复与掉帧 | 能解释输入处理计数、采样序号和动作帧的关系；暂停期间不误推进实验 |
| 4. P2 输入 | 启用控制，执行中立、轻拳、释放；同时操作 P1，再在两种朝向下测试左右输入 | P2 输入与预设一致，结束或停止后不粘键；P1 继续响应设备；绝对方向与两条输入路径均一致 |
| 5. 原生槽 | 备份并选定预先分配容量的实验槽，导入短预设并播放 | 仅目标槽启用；不进入录制分配；P1 控制归属不变；播放结束恢复启用状态 |
| 6. 设置 | 从运行时枚举取得防御值，修改后查看面板并实际攻击 | 参数读回、菜单显示与防御行为一致；记录修改前后值 |
| 7. 中断 | 实验中停止、关闭控制、离开训练或重置脚本 | 本工具停止控制并记录原因，不重放旧命令 |
| 8. 重复 | 固定双方位置、资源和设置，多次执行相同输入 | 输入与结果轨迹一致；不一致项有证据可定位，未解释前不发布机制结论 |
| 9. 撤销 | 游戏退出后撤销部署 | 原有文件恢复，本工具新增部署文件移除，其他 Mod 与实验产物保留 |

`play` 是有界播放窗口，不等同于已经证明“一次完整预设恰好播放一次”。原生播放循环、起始延迟、结束信号和冻结期间行为都需在步骤 5 校准。

## 实验报告最小内容

- 实验 ID、记录时间、游戏和工具版本、依赖锁标识。
- 模式、双方角色、控制类型、位置、资源、训练设置及 P1 是否人工操作。
- 实际输入、采样时钟和阶段、原始轨迹及样本定位；画面证据按研究需要另行提供，不作为运行前提。
- 结果属于支持、反驳还是不确定；注明缺失字段、超时、中断与重复性。
- mock 数据明确标为工具演示，不能被引用为游戏行为证据。

## 当前未覆盖

完整模拟暂停/单步、整场状态快照恢复、本地 Versus 兼容性、全部训练菜单项，以及每个角色的专有资源不在首版验收承诺内。需要这些能力时应先确认真实接口和实验语义，再扩充协议与测试。
