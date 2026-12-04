---
document_role: research
---
# SF6 自动启停与进入训练调研

调研及实施日期：2026-12-02。本文保留参考来源与路线选择；当前命令、运行步骤与实测结果分别见[协议](protocol.md)、[部署](deployment.md#自动启停与进入训练)和[验证记录](validation.md)。用户已确认 Steam 保持登录，游戏启动不需要输入账户；本任务的“登录”指游戏标题、联网与模式入口流程。

## 结论

启动现有 Steam 游戏有标准入口；标题后导航存在可参考的开源 REFramework 实现；直接启动训练也有作者发布的现成 Mod。但是，本次没有找到已经核对源码、许可清楚且可直接纳入 SF6-Lab 的完整“启动到离线训练”模块，也没有发现经官方文档确认的 SF6 专用 `-training` 启动参数。

实现将进程启动与游戏内流程分开：前者由 Python 负责，后者由游戏内脚本读取真实流程状态并发起有限操作。复用以下开源程序的 UIFlowManager 访问方式，具体导航入口由本机原生类型探针确认。没有引入第三方快启 Mod、HTTP 服务或桌面输入工具。

采用正常初始化后导航的路线，保留游戏自身登录、资源与 DLC 初始化。现成快启 Mod 未纳入运行依赖。标题的通用 UIAgent 确认没有效果；本机探针找到 `UIFlowTitle.FlowMain.Wait.EventDecide(false)`，已完成正常登录、模式导航、选边、场景和双方选人确认，并通过完整训练就绪与采样检查。最终相同版本的两轮后台实测见[入场验收](validation.md#2026-12-02-自动启停与训练入场验收)。

## Steam 启动与账号边界

- Valve 的 Steamworks `ISteamApps.GetLaunchCommandLine` 文档明确描述 `steam://run/<appid>//<command line>/`，`GetLaunchQueryParam` 说明 Steam URL 的查询参数由应用读取。这证明 Steam 有启动及传参机制，不证明 SF6 接受任意训练参数。[Valve 官方 API](https://partner.steamgames.com/doc/api/ISteamApps#GetLaunchCommandLine)
- 已核对的 SF6 开源程序使用 `steam://rungameid/1364780` 启动：`windows/agent.py` 的 `launch_all()` 先检查 `StreetFighter6.exe`，第138–140行通过 `subprocess.Popen(["cmd", "/c", ...])` 打开 URI。这个例子只验证作者实现选择，不能证明本机无焦点抢占。[作者源码](https://github.com/rappzIT/sf6-replay-bot-youtube/blob/main/windows/agent.py#L133)
- Valve Developer Community 的 `Steam_browser_protocol` 与 `Command_line_options` 页面本次返回403；未把搜索到的二手参数列表当作已核对官方全文。实施优先使用已核实 URI，不新增猜测参数。[协议入口](https://developer.valvesoftware.com/wiki/Steam_browser_protocol)
- Capcom 官方说明将 CAPCOM ID 需求限定在仅限在线的内容；官方手册把 Training 放在 Fighting Ground 的 Practice 下。没有依据要求为了离线实验新增账号登录自动化，也不能因此保证所有首次启动、授权校验和补丁场景永不联网。[官方账号说明](https://game.capcom.com/manual/SF6/en/ps4/page/1/1)、[官方训练手册](https://game.capcom.com/manual/SF6/en/ps5/page/6/3)、[Capcom Steam 商品说明](https://store.steampowered.com/app/1364780?l=english)
- 本任务已由用户明确为复用现有 Steam 会话，因此不读取密码或登录缓存，不切换 Steam 离线模式，也不研究自动输入账号。

## 可复用的 MIT 源码：SF6 Replay Bot

仓库：`rappzIT/sf6-replay-bot-youtube`，固定提交 `8b7f3a1adc8eeea654cddd4b6acd444a88b9ae4e`，文件 SHA-256 见[依赖锁](../dependency-lock.json)的 `startup_reference`。[许可证](https://github.com/rappzIT/sf6-replay-bot-youtube/blob/8b7f3a1adc8eeea654cddd4b6acd444a88b9ae4e/LICENSE)为 MIT，copyright 2026 rappzIT。它面向自动播放回放，不是训练启动工具；作者也明确只在自己的配置上验证，内部流程名可能随补丁变化。[README](https://github.com/rappzIT/sf6-replay-bot-youtube)

准确文件是 [reframework/orchestrator.lua](https://github.com/rappzIT/sf6-replay-bot-youtube/blob/main/reframework/orchestrator.lua)，主要参考点：

| 符号／位置 | 已读源码事实 | 对本任务的意义 |
|---|---|---|
| `flow_items()`／`top_flow()`，145–155行 | 读取 `app.UIFlowManager._Handles._items[0].<Param>k__BackingField` 的类型全名 | 可参考结构化流程识别，不依赖截图 |
| `re.on_pre_gui_draw_element`／`agent()`，119–135行 | 收集 GameObject，再取 `app.UIAgent` 组件 | 对象获取依赖 GUI 更新回调；后台是否仍更新要实测 |
| `press(target, method)`，243–252行 | 安排 `a:call(method, 2)`；在 `UpdateBehavior` 前执行 | 源码使用 `InputRight`、`InputDecide`、`InputCancel` 等游戏内事件 |
| `write_key()`，74–117行 | hook `InputState.Update` 和 `InputDeviceStateKeyboard.GetDigital`，写 `_State._Keyboard._Keys` 的 `Flags` 与 `TriggerFrame` | 这是进程内输入注入；未调用 OS SendInput。该文件没有 `getNextInput` 符号 |
| `tick()` | 根据流程名与稳定时长执行回放菜单路线 | 只能参考状态检查方式，不能照搬 CFN 路线到训练 |

本机枚举探针已确认 `UIAgent` 调用里的实参 `2` 是 `InputDigitalFlag.Trigger`，不是 P2 索引。菜单导航与训练中的 P2 战斗输入属于不同入口，进入训练就绪后结束菜单导航。

源码中的标题与模式选择分支尝试内部 Tab 输入，但 README 仍把 TRUE Faster StartUp 列为必要依赖。其“标题无法从游戏内跳过”的说法应理解为该项目当前实现限制，而非证明所有原生路径均不可行。无需引入这个项目的 HTTP 服务、Telegram、OBS、上传或系统开机登录部分。

选边观测还参考了 [sf6Access 的 SideSelectHooks.cs](https://github.com/Ali-Bueno/sf6Access/blob/main/SF6Access/Hooks/SideSelectHooks.cs)：`ArrPadIconCtrl[0].get_PlayState()` 以 `POS_1P`、`POS_2P`、`DEFAULT` 字符串区分稳定位置。最终脚本自行实现该状态读取，先确认控制器 0 为 P1，再发出原生确认；本机 `POS_1P` 路线已实测。没有安装或复制该项目的插件实现。

## 现成候选：TRUE Faster StartUp with REframework

作者 MafuyuKinoshita，Nexus Mod 2538，已读作者页面顶部显示版本2.3。文件页明确 `fastersf6.v2.3.main_menu.zip` 会进入主菜单，加载后可用空格改变启动目的地为训练；作者描述也声明可直达训练。[作者文件页](https://www.nexusmods.com/streetfighter6/mods/2538?show_file=9194&tab=files)、[作者描述页](https://www.nexusmods.com/streetfighter6/mods/2538?BH=0)

作者另提供 `fastersf6.v2.2.training.zip` 默认直达训练；更新记录含2.4的新DLC检测／登录处理与2.1的默认角色Ryu问题修复。顶部版本与更新记录不一致，不能认定2.3为最新，需下载实际包核对版本。[训练包页](https://www.nexusmods.com/streetfighter6/mods/2538?show_file=9175&tab=files)、[作者更新记录](https://www.nexusmods.com/streetfighter6/mods/2538)

对当前涉及角色与DLC的实验，建议先保留正常初始化与游戏登录，仅自动确认和导航。快启Mod作为独立候选验证，不能默认其跳流程行为适合正式实验。

这与 MegaBlast 的旧版 Faster Startup（Mod164）不是同一个工具；旧工具主要修改启动画面，不能混用名称来推定直达训练。[旧工具作者页](https://www.nexusmods.com/streetfighter6/mods/164)

限制：本次未取得2538的 Lua 源码或压缩包，无法确认实际调用方法、默认训练版参数、联网等待行为及当前 build 兼容性。作者描述页的搜索缓存列出修改／素材复用需作者许可，且不允许重新上传；不能把它标为开源或直接复制进项目。部分页面直接访问403，已核对可读文件页及作者页搜索摘录，没有绕过登录或下载限制。

## 本机固定依赖的补充核对

本机 `.deps/sf6_tools/reframework/autorun/Training_ScriptManager.lua:94` 确有 `app.bBootFlow.UpdatePhaseTransition` hook，但用途是清空 ticker 队列，不是跳标题或启动训练。固定提交 `c7c72b6eef0c402d91158732818de7e4106a1975` 与版本来源见项目 `dependency-lock.json`。[固定上游文件](https://github.com/Wael3rd/SF6_Tools/blob/c7c72b6eef0c402d91158732818de7e4106a1975/reframework/autorun/Training_ScriptManager.lua#L94)

本机既有 [native_setup_ready.json](../artifacts/native-probe/native_setup_ready.json) 已取得以下原生定义与运行记录。它采于进入训练的过程，未覆盖完整冷启动。

| 已有证据 | 能支持的结论 | 尚缺内容 |
|---|---|---|
| `bFlowManager.FlowWork` 的 `_FlowMap`、`_SceneId`、`IsTransitioning`，以及 `bFlowBase._Phase` | 可研究结构化场景与阶段观测 | 标题、联网、主菜单的当前版本阶段含义 |
| `TrainingManager.SetFighter(FighterDesc, FighterDesc)`、`SetStage(StageDesc)`、`RequestTrainingFlow(bool)` | 当前版本确有角色、场景与训练流程相关方法 | 调用的有效阶段、参数值及前置初始化；方法存在不证明可从标题直接调用 |
| 被动顺序 `SetFighter → RequestTrainingFlow → setupDesc → RequestTrainingFlow → SetupBattleMain` | 正常入场涉及多步准备 | 该记录没有参数、完整调用链和每步前后状态，不能直接照顺序重放 |
| 早期 `setup` 试验曾出现菜单与双描述符不一致 | 入训练后需要核对实际配置 | 后续切换实测见[角色与控制模式往返](validation.md#角色与控制模式往返) |

现有 [Lua 入口](../mod/reframework/autorun/sf6_lab.lua) 在 `re.on_frame` 轮询文件桥，不依赖战斗采样回调接收命令；[startup.lua](../mod/reframework/autorun/sf6_lab/startup.lua) 提供启动阶段观测与导航。`control` 和 `setup` 仍要求已进入训练，不用于启动导航。[协议](protocol.md)规定重启时不执行遗留命令，启动程序等待新 ID 的握手，再明确发起入训练命令。

## 最小接入方案

已实现 `game status/start/stop/restart/train`，使用现有 Python 控制程序、文件桥与 REFramework。Python 管进程，游戏适配层管原生流程，核心管理一次请求及结果；训练输入的准入条件保持不变。下表说明完成条件，实际通过范围以验证记录为准。

| 顺序 | 执行方与操作 | 完成证据 |
|---|---|---|
| 1. 结束实验 | Python 发 `stop`、关闭 P2 控制，保存当前回执与结果 | 清理结果已记录；失联时明确保留旧实验结果未知 |
| 2. 关闭游戏 | 按已核实的可执行路径、PID 与进程启动时间定位；先尝试正常关闭，有界等待后按测试重启策略结束该进程 | 旧进程实际退出，而非关闭请求已发送 |
| 3. 部署并启动 | 需要更新时复用现有部署清单；经 Steam URI 启动 SF6 | 新进程身份、源码／副本核验及新 ID 的桥接响应 |
| 4. 处理启动流程 | Lua 读取真实流程状态，等待初始化／正常联网流程完成，再对已确认的提示或模式入口提交游戏内部操作 | 每次操作的阶段、目标、参数与状态变化；无法识别的界面明确停在哪一步 |
| 5. 进入离线训练 | 使用经过探针验证的原生训练入口或有限的菜单事件导航 | 训练 FlowMap、初始化与转场标志、双方实际角色／控制配置一致 |
| 6. 交回实验 | 停止菜单操作，执行短只读采样，按测试请求启用 P2 | 战斗回调持续推进、数据可读，再运行原有实验 |

Windows 的 `CloseMainWindow` 只请求关闭，程序可以弹出确认或拒绝退出；`Kill` 后仍需等待进程退出。正常退出与结束进程两种路径均要在本机验证，避免把“发出了关闭请求”记为已停止。[Microsoft 进程关闭说明](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.closemainwindow)、[等待强制结束](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.kill)

原生菜单操作优先安排在已核实的游戏更新阶段。REFramework 文档建议减少在 `on_frame`／`on_draw_ui` 中调用游戏方法；可参考上述源码在 `UpdateBehavior` 阶段执行待办，但具体入口仍须实测。[REFramework 回调文档](https://cursey.github.io/reframework-book/api/re.html)

每轮只由一个控制程序持有启动任务。启动命令完成后结束导航；不设置无条件常驻“回训练”，以免用户自行返回菜单时被重新拉入训练。记录阶段变化即可，不逐帧倾倒全部对象。至少保留任务 ID、新旧进程身份、源码身份、阶段耗时、原生调用及回读差异；这是定位启动失败与控制模式部分更新所需的最小证据。

## 验证顺序与通过条件

1. **只读启动采样**：通过 `flow_status` / `flow_probe` 捕获标题、联网、模式选择与入训练的流程；区分菜单 Flow、游戏 Flow 和就绪状态，记录实际方法参数。
2. **独立启动验证**：脚本关闭并重开游戏，确认新进程与新桥接。Steam 启动窗口可能自行取得焦点；记录前台变化，不以未使用 Computer Use 推定不占用桌面。
3. **独立入训练验证**：在已就绪的主菜单执行经过确认的原生路线，用户焦点留在其他应用；回读双方角色、控制类型、训练就绪与持续采样结果。
4. **完整循环验证**：关闭 → 可选部署 → 启动 → 正常初始化 → 训练 → 基础实验，建议连续三次成功并保存独立证据。旧实验不重放，启动任务结束后不再操控菜单。
5. **故障验证**：网络等待、资源加载、原生调用后状态不匹配分别返回所处阶段、最后一次操作及差异，不将超时自动变成无界重开循环。

测试快启 Mod 时，对照正常启动的角色可用性、默认角色、控制模式与训练配置。涉及 Ingrid 等 DLC 角色时，应保留正常授权初始化；是否可在快启工具的配置中满足这一点，需先检查实际包。只有通过这些检查，才能选择快启依赖作为步骤4–5的实现。

## 仍需验证的最小问题

1. 更新、网络异常和未识别弹窗等未覆盖流程；脚本应保留所停阶段，不能盲目确认。
2. 不同存档角色、DLC 与训练配置的入场兼容性；正常入口仍需回读双方实际配置。
3. 最小化和主动桌面输入场景；后台采样的前台归属记录不能代替全部桌面并发验收。

自动入训练的验证不会提升现有训练中控制模式或角色切换的验收状态；这些功能仍按各自结果独立记录。
