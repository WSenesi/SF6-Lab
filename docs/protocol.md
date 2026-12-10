# 本地命令协议 v1

简体中文 · [English](en/protocol.md)

游戏中的文件桥位于 `<game>/reframework/data/sf6_lab`。REFramework 路径相对于其数据目录，离线测试可向 CLI 指定临时桥目录。实机覆盖见[验收说明](validation.md)。

<a id="transport"></a>

## 命令传输

命令发布后，`send --wait`、启动握手和训练入场在读取回执遇到 `PermissionError` 时，按原 ID 每隔 50 毫秒重读一次，连续失败最多额外读取 5 次，并受原等待期限约束。重读期间只访问回执文件。持续拒绝访问返回 `unknown`；错误信息包含命令 ID、该轮连续读取次数、耗时、`errno` 和可用的 `winerror`。其他读取异常沿用各自的处理规则。`result` 仍是单次查询。

一个桥目录同时由一个控制程序使用。控制程序先写临时文件，再原子替换 `command.json`。命令包含 `schema: 1`、`id`、`op` 和对象 `args`。每条新命令使用新的 ASCII ID，长度 1–64，只允许字母、数字、下划线和连字符。Lua 将回执写入 `responses/<id>.json`，包含 `schema`、`id`、`status` 和结果对象 `result` 或错误字符串 `error`。

| 回执状态 | 含义 |
|---|---|
| `accepted`、`running` | 已接收或正在执行，可继续查询 |
| `completed`、`failed` | 已完成或已失败 |
| `unknown` | 命令已结束跟踪，实际执行结果无法确认 |

完整命令（含元数据）使用 UTF-8 JSON，最大 1 MiB。`make_command` 构造信封，`Bridge.submit` 在发布前校验，Lua 分发前再次校验。非有限数值、未定义的信封字段或操作参数会被拒绝。

每次脚本加载期间，同一 ID 最多分发一次。输入序列、回放、槽导入、设置变更、角色配置与训练入场都在 `accepted` 回执落盘后开始。`stop` 直接清理。回执写入失败时，轮询只补写已有结果。

启动时 Lua 扫描历史回执，包括邮箱已被 `status` 或 `stop` 替换的采样任务。终态回执阻止重放，遗留的 `accepted`、`running` 转为 `unknown`，终态落盘后释放单命令邮箱。损坏的回执先备份到 `backups/`，再写入恢复结果；备份失败时保留原件。启动时发现没有回执的遗留命令会返回 `failed` 和 `startup_stale_command`。启动读取或恢复出错时先重试，再分发新命令。日常轮询只检查当前任务。REFramework 的 `fs.read` 对空文件和不存在的文件都可能返回空字符串，存储层用 `fs.glob` 核对确切路径来区分两者。

采样、角色配置与入场互斥。`setup` 可以先结束已有采样，`enter_training` 在已有采样或配置时拒绝入场。入场期间可用 `status`、`flow_status`、`flow_probe`、`stop` 和关闭控制，待入场结束后才能启用控制。发布后超时、回执读取或格式错误，以及已保存的 `unknown`，均由 CLI 打印命令 ID 并以退出码 3 返回。已提交的操作可能仍在游戏内推进，先用 `result` 或 `status` 查询，必要时发 `stop`。变更命令超时后禁止自动重发。文件轮询与战斗计帧使用各自的时钟。

<a id="operations"></a>

`observe` 和 `sequence` 可传布尔参数 `capture_boxes`（默认关闭）。例如 `{"frames":60,"capture_boxes":true}`。双方每帧的 `super_gauge_raw` 是原生 Super 槽读数。开启后，`p1.boxes`、`p2.boxes` 和 `projectiles` 各含 `count` 与 `items`，零项以 `count=0` 判断。矩形保存原始偏移、尺寸和类别 `attack`、`hurt`、`push`、`clash_candidate` 或 `other`。道具条目记录 `owner`、本次采集内的 `track_id`、槽位、原始坐标、动作 ID 和同格式的框。以同槽连续观测到的同对象及阵营关联各帧；采样之间未观察到的槽位复用无法区分。字段读取失败见 `diagnostics`。判定结果用生命、硬直等读数交叉核对。

## 操作

| op | args | 行为 |
|---|---|---|
| ping | `{}` | 只读查询桥版本与能力 |
| status | `{}` | 查询活动采样、待完成配置或入场、上下文与计数器 |
| flow_status | `{}` | 查询游戏/UI 流程与训练上下文，训练外也可调用 |
| flow_probe | `{}` | 读取当前流程对象、字段和方法签名，用于导航诊断 |
| enter_training | `{}` | 发起一次游戏内导航，进入离线训练后 P2 控制保持关闭 |
| control | 布尔值 `enabled` | 启用或关闭实验控制 |
| setup | `character_id`、`control_type`、`color_id`、`costume_id` 至少一项 | 通过原生选人流程配置 P2，核对重建后的战斗与双方 HUD |
| observe | `frames`（1–3600），可选对象 `metadata` | 只读采样指定帧数 |
| sequence | `steps`，可选 `direction_mode`、`target_action`、`metadata` | 单侧每段传 `mask, frames`，双侧每段传 `p1_mask, p2_mask, frames`。整条序列使用同一格式，掩码 0–1023，总计最多 3600 帧 |
| slots_export | `slot`（0–7） | 将当前 P2 角色的原生录制槽导出到回执 |
| slots_import | `slot`、`inputs`（1–3600 个掩码） | 备份原内容，将原生录制数据写入已有容量的槽；容量不足时拒绝导入 |
| play | `slot`、`frames`（1–3600），可选 `metadata` | 只启用指定槽，播放并采样，结束后恢复槽启用状态与权重 |
| setting_guard | 整数 `value` | 使用运行时校验的防御枚举值，记录修改前后值 |
| stop | `{}` | 停止本工具的回放或输入，中断采样，将待完成的配置或入场结束为结果未知 |

共享时间线要求每个战斗更新都收到双方输入回调，各自按自身朝向解释相对方向。回调缺失或战斗输入回读与写入不符时，序列失败，轨迹保留出错帧。`p1_requested_mask`、`p1_applied_mask` 和 `p1_applied_input_callbacks` 描述 P1，无前缀的对应字段和可选目标动作描述 P2。零掩码显式松开该侧全部按键。玩家操作 P1 时使用单侧格式。

公开输入位为上=1、下=2、右=4、左=8、LP=16、MP=32、HP=64、LK=128、MK=256、HK=512。上下、左右分别互斥。原生 `pl_input_new` 和 `pl_sw_new` 为左=4、右=8，适配器在写入和采样时转换。录制槽导入导出保留缓冲区原始值，其方向与回放行为仍待实机标定。

脚本加载时控制关闭。`control {"enabled": true}` 要求确认离线训练上下文，先持久化接收回执再启用，后续输入与配置要求训练处于运行中。`control {"enabled": false}` 在任意上下文可用，释放输入与回放，以 `control_disabled` 结束活动序列或回放采样，将待完成配置或入场标记为 `unknown`。只读观察可继续。结果包含当前状态与 `cleanup_errors`，清理失败返回失败回执。游戏内面板共用该控制状态，受控玩家由序列格式决定。

<a id="native-training-entry"></a>

### 进入离线训练

入场时若主菜单自动打开邮件列表，脚本等待顶层列表可接收输入，调用一次该列表的原生返回事件，并在 `events` 中记录 `mailbox.EventCancel`。随后按新的顶层界面继续导航。

`flow_status` 与 `flow_probe` 可在控制关闭和训练外只读使用。`flow_status` 返回可读的 `flow_map`、`main_flow`、`scene_id`、`transitioning`、`ui_flows`、`top_ui`、`ui_state` 和 `training`。原生对象缺失时对应值不可用。`flow_probe` 另附对象、原生类型和方法签名。

`enter_training` 单独授权菜单导航，要求没有活动采样、配置或入场。它关闭控制、释放输入和回放，保存 `accepted` 后初始化入场状态。在 `re.on_pre_application_entry("UpdateBehavior", ...)` 中执行导航和就绪检查，在 `re.on_frame` 继续轮询文件。选人与设置确认沿用游戏已加载的值，按 `TeamId` 区分双方。队内索引 `PlayerIndex` 在两边都可能是 0。入场完成即结束导航，随后可用 `setup` 修改 P2。

完成要求离线训练就绪，双方菜单、训练及流程描述符与实际角色和操作类型一致，连续完成的适配器观测还需显示战斗回调推进。进度与终态尽可能保留 `operation="enter_training"`、`stage`、`last_snapshot`、`events`、`elapsed_seconds`、`poll_count`、`native_request_cancellable=false`。就绪观测含 `players`，终态另含 `reason` 和 `cleanup_errors`。`status.entry` 返回待完成 ID、轮询次数与最近结果。

原生异常、适配器达到 180 秒实际耗时或核心达到 18000 次更新轮询都返回 `unknown`，上限在更新回调中检查。停止、关闭控制或关闭脚本也会将入场结束为 `unknown`，取消后续导航；已经提交的游戏请求仍可能完成。重启恢复保留已有证据。识别到在线或不兼容模式返回 `failed` 和 `entry_unsupported_battle_mode`。每次原生调用前记录尝试事件，抛错时保留本次快照与事件，停止重试。事件表示已尝试调用，需回读才能确认游戏接受。

Python 的 `game train` 只提交一次入场命令，随后核对离线训练未暂停，取得六条可读且回调推进的只读样本再报告就绪。客户端等待超时不会取消 Lua 请求。[操作与结果文件](deployment.md#自动启停与进入训练)

<a id="sequence-directions"></a>

### 序列方向

`direction_mode` 作用于整条序列。

| 值 | 水平位 | 换算时点 |
|---|---|---|
| `absolute`（默认） | 4=屏幕右，8=屏幕左 | 写入时转为原生位 |
| `relative_initial` | 4=前，8=后 | 每侧整条序列沿用接收命令时基线中的朝向 |
| `relative_current` | 4=前，8=后 | 各侧写入前在输入回调中读取当前朝向 |

上下和攻击位保持原值。朝左时相对模式先互换 4 和 8，再把公开水平位转换为原生位。`relative_initial` 要求基线的 `initial_sample.p2.rl_dir` 可读且为布尔值。双侧位移检查确认 `rl_dir=true` 朝右、`false` 朝左。修正后的 P2 朝右完整位移复验见[验收范围](validation.md#当前验证范围)。

`requested_mask` 保存所选模式下的公开值，`applied_mask` 保存回调实际写入的原生值。`pl_input_new` 与 `pl_sw_new` 保持原生编码。每位玩家的 `input_directions` 将 `pl_input_new` 解释为 `absolute_mask`、`relative_mask`、`absolute_direction`、`relative_direction` 与 `facing_right`。方向数字使用小键盘记法，5 为中立，绝对 6 为右，相对 6 为前。出现互斥方向位时数字方向不可用。

<a id="target-action-observation"></a>

### 目标动作观测

可选 `target_action` 的结构为 `{"character_id": integer, "action_id": integer}`。两项均为 0–2147483647 的原生整数 ID，角色必须与当前 P2 匹配。调用方提供该角色目标招式的动作 ID。

首帧输入前采集 `initial_sample`，阶段为 `initial_sample_phase="command_acceptance/pre"`；读取失败记入 `initial_sample_error`。以基线和逐帧前值比对 P2 动作。`action_events` 中的 `action_changed` 或 `same_action_frame_reset_candidate` 事件含 `sample_index`、`callback_tick`、`from_action_id`、`action_id` 以及可读时的 `action_frame_raw`。指定目标后，轨迹与终态回执都含 `target_result`。

| `outcome` | 含义 |
|---|---|
| `triggered` | 已观察到动作 ID 切入目标，首次位置见 `first_sample_index`、`first_callback_tick` |
| `inconclusive` | 未观察到切入目标，同时存在中断、动作观测缺失或仅发现同 ID 帧回绕候选 |
| `other_action` | 完整窗口中动作 ID 切换到了其他动作 |
| `not_observed` | 完整窗口中未观察到切入目标的新动作转换 |

结果另含 `target`、`observation_completed`、`action_samples_complete`、`same_action_restart_candidate`。采样窗口完整后，即使清理出错导致命令失败，`observation_completed` 仍可为真。基线中已经执行的目标动作不计作新触发。同 ID 帧回绕需标定后才能确认重启。判定游戏内部指令识别是否成功需要独立的内部状态。

<a id="native-training-setup"></a>

### 原生训练配置

`setup` 只修改 P2。控制须已启用，离线训练未暂停，初始菜单、描述符与实际玩家配置一致。至少传一项参数。整数范围 0–2147483647，`control_type` 只接受 0（经典）或 1（现代）。角色 ID 还需在固定普通名单（1–22、25–33）中，并匹配 `app.EPlayerType`。此校验只涉及枚举，DLC 角色和服装所有权另计。

换角色时未指定的服装与颜色默认为 0，其余省略项保留原值。清理输入、保存 `accepted` 后，下一次 `UpdateBehavior` 通过 `MenuFunc.ChangeControlType` 排入 P2 模式变更，请求 `CharacterSelect` 并应用 `tf_SelectMenu`。原生选人流程按队伍确认角色，服装和颜色使用菜单自己的选项索引。若当前战斗和两侧 HUD 已匹配请求，可直接回读完成。

选人和加载资源时返回 `running`。完成要求离线训练就绪、P1 配置保持原值，菜单、训练及流程描述符、mediator 与 HUD 一致，并连续两次观测匹配且战斗回调推进。重新入场会重置战斗状态。

结果含 `before`、`desired`、`requested`、`last_snapshot`、`poll_count`、`start_callback_tick`、`native_request_attempted` 和 `native_request_cancellable=false`。`selection_events` 记录场景变化和队伍确认；快照中的 `hud_input_icons` 尽可能保留双方原始字形。实测版本中 `<TYPEICON n>` 表示经典，`<TYPEICON c>` 表示现代。终态另含 `reason`、`callback_tick` 和可能的 `cleanup_errors`。

最多等待 1800 次 `UpdateBehavior` 轮询。超时、停止、关闭控制、P1 配置改变或原生异常均结束为 `unknown` 并关闭控制。停止会结束后续导航，游戏仍可能完成已提交的转场。恢复中的非终态回执保留已有记录，新请求前先重新读取当前配置。

<a id="results-and-evidence"></a>

## 结果与证据

采样终态含相对桥目录的 `trace_file`、`sample_count` 和结束原因。轨迹是含元数据和有界样本的 JSON 文档。`initial_context.character_ids` 按 P1、P2 顺序存储检测到的角色 ID，双方均可读取时，`control_types` 以相同顺序存储原生 `InputType`。双方输入与状态按实际可读值保存，缺项与零值分开。回调序号与动作帧分别记录，逻辑帧时钟仍待标定。

上下文一次读取原生标志 `training_state.transitioning`、`reloading`、`setup_finished`、`refresh_requested`。离线训练就绪要求四项依次为 false、false、true、false，并通过模式及对象检查。标志缺失或不可读时上下文保持未确认，配置快照复用该结果。

每条样本的 `diagnostics` 按测量路径（如 `p1.vital_new`）记录读取错误或 `unavailable`。`data_quality` 的值如下。

| 值 | 含义 |
|---|---|
| `complete` | 所请求字段全部可读 |
| `partial` | 双方都有测量值，部分字段缺失 |
| `unavailable` | 至少一侧无可读测量值。保留该样本并以 `sample_unavailable` 结束采样；第一条样本前即停止也使用该质量值 |

轨迹与终态汇总最差样本质量及每个路径的首次诊断。报告列出可读字段与诊断。REFramework JSON 可能将空 Lua 表编码为 `null`。报告读取器将显式空 `samples` 规范为数组，将空 `metadata`、`diagnostics` 规范为对象。缺少 `samples` 或非空容器类型错误仍视为无效。`metadata` 是调用方声明，运行时基线、上下文及采样单独保存。

控制关闭时可以只读观测。完成、停止、回调错误与脚本关闭共用清理流程，释放本工具输入、恢复回放并将错误记入 `cleanup_errors`。原生回放与脚本输入互斥。桥在采样结束时写入缓冲区。上下文失效时停止变更并记录中断。

CLI 的 `report` 按玩家术语汇总单条轨迹，在方法部分说明计时口径，从第 1 帧起标记输入和观测事件。持续时间来自 `steps[].frames`，实际输入来自样本。技术附录保留来源校验和、诊断与原始 ID。角色招式名称对应实测版本及已标定的观测。多轮调查使用[操作 skill 与报告模板](../skills/sf6-training-lab/SKILL.md)，时序和采样阶段的复验见[验收说明](validation.md)。
