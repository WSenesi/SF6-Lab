# 训练 CLI 速查

以下命令从 SF6-Lab 根目录运行。`Send-Lab`、`$bridge`、`$run` 取自 [skill 入口](../SKILL.md)。实际 CLI 形式为 `python scripts/lab.py send <op> --args-file <参数.json> --bridge-dir <桥目录> --id <唯一ID> --wait <秒>`。每个桥同时由一个控制端使用。

## 选择角色与控制方式

入场后保存 `game train` 的 `entry.result.players` 作为还原基线。两项依次对应 P1、P2。`menu` 提供角色、控制、服装和颜色四个值。运行 `Send-Lab control @{ enabled = $true }` 后设置 P2。例如 `$s = Send-Lab setup @{ character_id = 32; control_type = 1 } 90`。控制类型为经典 `0`、现代 `1`。单改模式时仅传 `control_type`。换人时省略服装和颜色会使用默认值，还原时显式传回原来的 `costume_id`、`color_id`。

| ID | 角色 | ID | 角色 | ID | 角色 |
|---:|---|---:|---|---:|---|
| 1 | 隆 Ryu | 12 | Lily | 25 | Sagat |
| 2 | Luke | 13 | A.K.I. | 26 | M. Bison |
| 3 | Kimberly | 14 | Rashid | 27 | Terry |
| 4 | Chun-Li | 15 | Blanka | 28 | Mai |
| 5 | Manon | 16 | Juri | 29 | Elena |
| 6 | Zangief | 17 | Marisa | 30 | C. Viper |
| 7 | JP | 18 | Guile | 31 | Alex |
| 8 | Dhalsim | 19 | Ed | 32 | 英格丽德 Ingrid |
| 9 | Cammy | 20 | E. Honda | 33 | Yasmine |
| 10 | Ken | 21 | Jamie | | |
| 11 | Dee Jay | 22 | Akuma | | |

表列工具接受的普通角色编号，DLC 角色还取决于本机可用内容。成功取 `$s.result.last_snapshot.players` 核对双方的 `menu`、`actual` 和战斗配置；`last_snapshot.hud_input_icons` 中经典为 `<TYPEICON n>`、现代为 `<TYPEICON c>`。训练重新载入会重置战斗局面，请在切换之后重新采基线。

## 观察、输入与目标动作

| 目的 | 命令／参数 | 核对依据 |
|---|---|---|
| 连接、当前训练状态 | `Send-Lab ping`、`Send-Lab status` | 工具版本、能力、P2 控制开关及双方当前角色和模式 |
| 当前菜单和加载阶段 | `Send-Lab flow_status`；需要诊断再用 `Send-Lab flow_probe` | 当前流程、过场和训练就绪标记 |
| 旁观双方 | `Send-Lab observe @{ frames = 60 }` | 轨迹 `samples[].p1/p2` 含方向、动作、位置与生命等可读字段；可在 P2 控制关闭时采样 |
| 发送输入 | `Send-Lab sequence @{ steps = @(@{ mask = 16; frames = 2 }, @{ mask = 0; frames = 30 }) }` | 经典 P2 按住轻拳 2 帧，第 3 帧松开，随后保持中立至第 32 帧。比较计划、写入、战斗回读与双方表现 |
| 追踪目标 | 给同一 `sequence` 增加 `target_action = @{ character_id = 1; action_id = 13 }` | 此例是已测版本中隆的后退动作。先设置隆、选择相对方向并输入后方（掩码 8），结合朝向及位移复核 |

无人值守时可发送双方共享时间线。例如 `Send-Lab sequence @{ steps = @(@{ p1_mask = 16; p2_mask = 32; frames = 1 }, @{ p1_mask = 0; p2_mask = 32; frames = 2 }, @{ p1_mask = 0; p2_mask = 0; frames = 12 }) }`。首帧双方按不同键，第 2 帧 P1 松开，P2 再保持 2 帧。每段显式指定双方输入，0 表示写入中立。真人参与时使用上表单侧格式。相对方向分别按各自朝向换算，现有 `target_action` 仍监测 P2。

观察窗口或输入序列总长为 1–3600 帧。序列中的每段输入至少持续 1 帧。长序列增加 `Send-Lab` 第三个参数的等待秒数。数字键盘方位按 2 下、4 左、6 右、8 上表示；相对坐标中 4 为后、6 为前。**输入参数使用位掩码**。示例中的 `mask=4` 在绝对坐标是屏幕向右，在相对坐标是前进。

| 参数 | 取值 |
|---|---|
| `direction_mode` | `absolute` 按屏幕方向，默认；`relative_initial` 按 P2 接令时的朝向；`relative_current` 根据每次输入时的朝向 |
| `mask` 方向 | 0 松开全部；上 1、下 2、右／前 4、左／后 8。斜方向将两个分量相加。左右、上下互斥 |
| `mask` 经典攻击 | 轻／中／重拳 16／32／64，轻／中／重脚 128／256／512。方向加攻击可同一步输入 |
| `mask` 现代操作 | 构建 `25071972` 所用映射为轻攻击 16、必杀技键 32、斗气格挡 64、中攻击 128、重攻击 256、辅助键 512。例：下＋必杀技键为 34。角色打出哪招需看动作和结果回读 |
| `metadata` | 可选 JSON 对象，记录实验题目、已核对的 Steam 构建号（`steam_build`）、组别与变量。采样得到的游戏状态另存在轨迹里 |

以经典隆、按接令朝向输入「下、斜下前、前＋轻拳、松开」为例。起步时先记一段中立，对照组可以把所有步的输入换为零。此调用测试该输入的实际结果。

```powershell
$motion = Send-Lab sequence @{
    direction_mode = 'relative_initial'
    steps = @(@{ mask = 0; frames = 8 }, @{ mask = 2; frames = 2 },
              @{ mask = 6; frames = 2 }, @{ mask = 20; frames = 2 }, @{ mask = 0; frames = 60 })
}
```

招式名没有通用的动作编号。首次使用某个目标时，先用已知指令触发一遍，比较中立对照、动作变化和可独立确认的招式特征，记录角色、构建和对应出处，再将编号填入正式试验。若无法确认名称，保留观察到的行为。`target_result.outcome` 的四种读法如下。

| 值 | 可以写入报告的结论 |
|---|---|
| `triggered` | 本轮第几帧首次观察到切入目标动作，见 `first_sample_index` |
| `other_action` | 完整窗口中切入了其他动作 |
| `not_observed` | 完整窗口中未观察到新的目标动作切换 |
| `inconclusive` | 窗口中断、缺少样本或只看到同一动作的帧值重置，无法判定 |

## 训练录制与防御

- 导出槽位用 `$slot = Send-Lab slots_export @{ slot = 0 }`。界面第 1–8 槽对应参数 0–7。保存原始回执，检查 `result.valid`、`num`、`capacity`、`inputs`。槽位随 P2 角色变化。
- 播放已录内容用 `Send-Lab play @{ slot = 0; frames = 90 }`。比较播放前、播放中、结束后的输入和双方生命等读数。播放与脚本输入分别运行。
- 写入预设用 `Send-Lab slots_import @{ slot = 0; inputs = @(...) }`，把省略号替换为实际录制缓冲值数组（1–3600 项且不超过槽位容量）。只对本轮允许覆盖、已有容量并能还原的槽执行。保留原回执；完成后导回原 `inputs` 并重新导出核对。原生录制缓冲使用自己的值，优先复用同角色导出的已知录制。空槽容量为零时可改用 `sequence` 测试自编输入，报告里注明实际走的接口。
- 从 `(Send-Lab status).result.capabilities.guard_values` 查询本构建防御项。例：若键 `3` 对应 `ALL_GUARD`，则 `$guard = Send-Lab setting_guard @{ value = 3 }` 开启全部防御，`Send-Lab setting_guard @{ value = $guard.result.before }` 恢复。保存首次回执，比较 `before` 和 `after`。要判断某次攻击是否被防住，另取该次交手轨迹。

## 恢复与结束

命令回执有 `accepted`、`running` 两种进行中状态，以及 `completed`、`failed`、`unknown` 三种终态。CLI 退出码 3 表示结果未知。使用 `python scripts/lab.py result <原ID> --bridge-dir $bridge` 查询。必要时运行 `Send-Lab status`、`Send-Lab flow_status` 检查当前阶段。生命周期的 `result.json` 记录阶段、桥接命令 ID 和最后快照。遇到登录等待时检查最后停留的流程；未识别的离线弹窗保留为阻塞。先查清原操作是否结束，再决定下一条变更指令。

1. `Send-Lab stop` 结束本轮采样和工具持有的输入或回放；查询最后回执的 `cleanup_errors`。若 `observe` 仍看到回放或非中立输入，记录实际读数。
2. 在修改过录制槽的角色仍在场时，还原并重新导出该角色的槽。还原防御设置。用 `Send-Lab setup` 传回入场时 P2 的四项配置，核对双方角色、操作模式及 HUD。
3. `Send-Lab control @{ enabled = $false }` 交还 P2，使用 `Send-Lab status` 和短 `observe` 核对。任务要求关闭游戏时运行 `python scripts/lab.py game stop --game-dir $gameDir`，再用 `game status` 确认 `process` 为空。
