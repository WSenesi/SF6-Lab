# 部署与撤销

简体中文 · [English](en/deployment.md)

本页说明安装、撤销、进程启停和文件桥连接。各功能的实机覆盖见[验证记录](validation.md)。

## 源码与部署副本

源代码保留在本仓库，部署工具将固定版本 REFramework 的 `dinput8.dll`、本项目 Lua 文件和第三方许可说明复制到指定游戏目录。Python 控制程序仍在仓库中运行。

```text
<game>/
├─ StreetFighter6.exe
├─ dinput8.dll
└─ reframework/
   ├─ autorun/          # sf6_lab.lua 入口与 sf6_lab/ 模块
   └─ data/sf6_lab/     # 许可说明、命令、响应和采样结果
```

REFramework 在游戏启动后加载 Lua。自动加载目录是 `reframework/autorun`，也可在 REFramework 的 `ScriptRunner → Run Script` 中手动加载。[官方加载说明](https://cursey.github.io/reframework-book/#loading-a-script)

更新 Lua 的顺序为退出游戏、按清单撤销旧部署、安装新版本、重新启动游戏。进程操作见下方 `game stop/start`。

本项目自动入口为 `reframework/autorun/sf6_lab.lua`。加载后通过本地 `status` 命令确认上下文与 hook，再以 `control` 命令启用 P2。控制默认关闭；REFramework 的 `SF6 Lab` 面板保留人工查看、启用和停止入口，日常实验无需打开面板。

## 依赖策略

依赖从作者 GitHub 来源下载到忽略目录 `.deps/`。[dependency-lock.json](../dependency-lock.json)记录固定版本、下载地址和 SHA-256，部署前重新校验加载器。

```powershell
python scripts/lab.py deps fetch
python scripts/lab.py deps verify
```

原始下载保存在 `.deps/downloads/`，加载器解压到 `.deps/reframework/dinput8.dll`，参考源码解压到 `.deps/sf6_tools/`。`deps verify` 校验原始下载与解压后的 DLL。要还原解压后的参考源码，重新执行 `deps fetch`。

锁定版本从统一的 `REFramework.zip` 提取 `dinput8.dll` 用于 Lua 部署。[锁定版本发布说明](https://github.com/praydog/REFramework-nightly/releases/tag/nightly-01451-22c713cef9372b918c08d3c0550fcec0ea6714e4)

SF6_Tools 源码用于核对上游实现与许可。部署文件以清单为准。

## 操作顺序

1. 获取依赖并完成哈希校验。
2. 确认游戏已退出，生成部署计划，检查目标游戏目录与将被写入的文件。
3. 明确执行安装；已有同名文件先按部署清单备份。
4. 后续启动游戏，先做只读验证，再按[验证清单](validation.md)启用控制。
5. 撤销前退出游戏；工具检查部署后文件是否被其他人修改，再恢复备份或移除本工具新增文件。

从仓库根执行以下命令，并将 `$gameDir` 设为本机 SF6 根目录。用 `plan` 预览改动，`status` 查看部署状态。`install` 和 `rollback` 直接修改游戏目录。

```powershell
$gameDir = "<本机 SF6 根目录>"
python scripts/lab.py deploy plan --game-dir $gameDir
python scripts/lab.py deploy status --game-dir $gameDir
```

后续明确执行部署时：

```powershell
python scripts/lab.py deploy install --game-dir $gameDir
```

后续明确撤销部署时：

```powershell
python scripts/lab.py deploy rollback --game-dir $gameDir
```

目标目录必须包含 `StreetFighter6.exe`，部署路径不能经过符号链接或目录联接。安装清单位于本仓库 `.local/deployments/<游戏路径摘要>/manifest.json`，原文件备份保存在同目录 `backups/<事务ID>/`；保留此目录才能按清单撤销。安装中断时会尝试撤销，若自动恢复失败，保留清单与备份，并按报错核查目标文件。已有有效部署须先撤销，再安装新版本。

计划会检查入口和必需模块（包括启动适配器 `sf6_lab/startup.lua`），并列出待创建的 `reframework/data/sf6_lab/responses`、`traces`、`backups` 目录。撤销保留这些目录及实验数据，不做递归清理。

遇到路径、文件冲突或校验错误时，对照部署计划与清单核查目标文件。

机器专用路径保存在本机配置或命令参数中。

撤销部署按清单恢复文件。要恢复游戏内设置，从导入回执的 `backup_file` 取得原录制槽数据，从设置回执取得修改前的防御值。

## 自动启停与进入训练

以下命令在 Windows 上使用，要求 Steam 已登录且游戏脚本已部署。`--game-dir` 明确指定含 `StreetFighter6.exe` 的目录；工具不自动搜索游戏库。Steam 路径默认读取当前用户注册表，也可用 `--steam-exe <Steam.exe 路径>` 指定。启动经 Steam URI `steam://run/1364780`，全过程不发送系统键鼠输入或主动激活游戏窗口。

| 命令 | 行为与完成条件 |
|---|---|
| `game status` | 返回匹配的进程身份；进程存在时读取桥接状态 |
| `game start` | 已运行时连接现有进程，否则启动一次；等待新 ID 的 `ping` 完成，表示桥就绪 |
| `game stop` | 尝试停止实验、关闭 P2 控制，再请求正常退出；等待后按同一进程身份终止并确认退出 |
| `game restart` | 先停止，再启动并完成桥接握手 |
| `game train` | 向已运行游戏提交一次 `enter_training`，核对未暂停训练状态及六条可读、回调推进的观察样本 |

进程操作核对可执行路径、PID 和创建时间；多个匹配进程或 PID 身份变化会报告失败。停止阶段即使桥失联，仍可继续关闭已定位的进程，并记录未确认的实验清理。启动握手使用新命令 ID；若握手恰逢脚本初始化而被判为启动前遗留命令，会换新 ID 重试只读 `ping`。旧实验命令不会随启动重放。

```powershell
python scripts/lab.py game status --game-dir $gameDir
python scripts/lab.py game start --game-dir $gameDir --timeout 120
python scripts/lab.py game train --game-dir $gameDir --timeout 210
```

`start` 完成只表示进程与桥就绪；`train` 才请求进入训练。示例给入训练等待 210 秒，为 Lua 的 180 秒上限及后续状态、采样核对留出余量。入场后控制仍关闭，下一节再启用 P2。正常入场路线已后台实测通过，角色/控制类型切换的验证状态见[验证记录](validation.md)。已识别的在线或不兼容模式返回失败，其余未识别阶段等待并保留最后状态。需要结束游戏或加载新部署时使用：

```powershell
python scripts/lab.py game stop --game-dir $gameDir --timeout 30
python scripts/lab.py game restart --game-dir $gameDir --timeout 150
```

每次操作创建 `artifacts/lifecycle/<运行ID>/result.json`，记录阶段、耗时、进程身份、命令回执、源码哈希及前台归属采样；`--output-dir` 可替换产物根目录。`all_samples_background` 只表示采样时游戏均不在前台；无采样或无法读取前台归属时不报告通过。训练就绪观察另存为 `ready_trace.json`，六条记录是未标定的战斗回调样本。

`--timeout` 默认 120 秒，用于客户端等待；进程系统调用另有有界等待。客户端超时不会取消已提交的入场请求，结果记录为 `unknown` 并保留命令 ID；Lua 自身的等待上限和停止语义见[入场协议](protocol.md#native-training-entry)。可用 `result` 查询原请求，用 `send flow_status` 读取所在阶段，或显式 `send stop` 取消后续导航；不要自动重复入场命令。需要结束本轮游戏进程时使用 `game stop`。

## 连接已加载的桥

首次游戏内加载后，先通过只读状态确认上下文、必需 hook 和能力，再通过本地命令开启 P2 控制。下例要求已部署含 `control` 的源码版本；各版本实测范围见[验证记录](validation.md)。提交变更命令前须恢复训练运行；暂停或暂停状态不明时命令会被拒绝。

先加载脚本，再提交新命令。脚本启动时处理数据目录遗留的命令，不重新执行旧 ID；遗留的 `accepted/running` 回执转为 `unknown`，损坏回执先保存原文再写入 `unknown`。脚本重载后应检查旧实验结果，使用新 ID 发起下一次实验。

```powershell
$bridgeDir = Join-Path $gameDir "reframework/data/sf6_lab"
python scripts/lab.py send status --bridge-dir $bridgeDir --wait 5
python scripts/lab.py send control --args '{"enabled": true}' --bridge-dir $bridgeDir --wait 5
python scripts/lab.py send setup --args '{"character_id":1,"control_type":0}' --bridge-dir $bridgeDir --wait 60
python scripts/lab.py send sequence --args-file experiments/p2-light-punch.json --bridge-dir $bridgeDir --wait 10
python scripts/lab.py send control --args '{"enabled": false}' --bridge-dir $bridgeDir --wait 5
```

示例将 P2 切到经典隆。等待 `setup` 返回 `completed` 再发序列。仅切换模式时可省略 `character_id`。恢复原角色时，从回执 `result.before.players` 的第二项取出 `menu` 的角色、控制类型、颜色和服装 ID，作为下一次 `setup` 的四个参数。

CLI 输出命令 ID 与结果。超时、发布后读取错误和持久化的 `unknown` 结果均以退出码 3 报告结果未知。用 `result <命令ID> --bridge-dir $bridgeDir` 查询，不自动重发；必要时另发 `send stop --bridge-dir $bridgeDir --wait 5`。回执写入失败后，Lua 轮询会重试发布已有结果。游戏脚本在下一次正常轮询时处理停止命令。

完成响应中的 `trace_file` 相对桥目录定位。将轨迹交给 `python scripts/lab.py report <轨迹路径> --output artifacts/report.md` 可生成含证据标记和文件哈希的摘要；游戏版本、初始条件和机制分析仍需实验者补充。
