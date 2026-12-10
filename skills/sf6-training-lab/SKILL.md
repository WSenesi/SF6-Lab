---
name: sf6-training-lab
description: 在本机 Street Fighter 6 离线训练中运行后台实验。用于启动或关闭游戏、进入训练、切换 P2 角色和经典／现代操作、构造方向或招式输入、采样双方状态、使用训练录制槽，以及从已有轨迹撰写玩家可读的调查报告。
---

# 街霸 6 训练实验

使用 Python 3.11+ 和 `scripts/lab.py`。游戏操作和读取均走文件桥。无人值守实验默认允许 AI 控制 P1 和 P2。用户明确表示要亲自验证或参与实验时，P1 留给用户，AI 只操作 P2。双控使用共享时间线，整条序列的每段都传 `p1_mask`、`p2_mask`、`frames`。真人参与时每段只传 `mask`、`frames`，P1 完全由玩家操作。仅分析已有轨迹时直接跳到「写报告」，可在游戏关闭时完成。

`observe` 和 `sequence` 可传布尔参数 `capture_boxes`（默认关闭）。例如 `{"frames":60,"capture_boxes":true}`。双方每帧的 `super_gauge_raw` 是原生 Super 槽读数。开启后，`p1.boxes`、`p2.boxes` 和 `projectiles` 各含 `count` 与 `items`，零项以 `count=0` 判断。矩形保存原始偏移、尺寸和类别 `attack`、`hurt`、`push`、`clash_candidate` 或 `other`。道具条目记录 `owner`、本次采集内的 `track_id`、槽位、原始坐标、动作 ID 和同格式的框。以同槽连续观测到的同对象及阵营关联各帧；采样之间未观察到的槽位复用无法区分。字段读取失败见 `diagnostics`。判定结果用生命、硬直等读数交叉核对。

## 找到本机实验环境

从本工具仓库根目录运行。若从其他工作区调用，请将命令的工作目录设为本工具的实际检出目录。Steam 已登录且本机已有部署时，可从部署清单取得游戏目录。

```powershell
if (!(Test-Path 'scripts/lab.py')) { throw '请切换到 SF6-Lab 仓库根目录' }
$locations = @(Get-ChildItem .local/deployments/*/manifest.json -ErrorAction SilentlyContinue |
    ForEach-Object { (Get-Content -Raw -Encoding UTF8 -LiteralPath $_.FullName | ConvertFrom-Json).game_dir } |
    Where-Object { $_ -and (Test-Path -LiteralPath (Join-Path $_ 'StreetFighter6.exe')) } |
    Sort-Object -Unique)
if ($locations.Count -ne 1) { throw '没有唯一的部署目录。请手动设置 $gameDir，再从设置 $bridge 的一行继续。' }
$gameDir = $locations[0]
$bridge = Join-Path $gameDir 'reframework/data/sf6_lab'
$steamManifest = Join-Path (Split-Path (Split-Path $gameDir)) 'appmanifest_1364780.acf'
$buildLine = Select-String -LiteralPath $steamManifest -Pattern '^\s*"buildid"\s+"(\d+)"' -ErrorAction SilentlyContinue | Select-Object -First 1
$steamBuild = if ($buildLine) { $buildLine.Matches[0].Groups[1].Value }
$run = New-Item -ItemType Directory -Path ("artifacts/experiment-" + [guid]::NewGuid().ToString("N"))
python scripts/lab.py deploy status --game-dir $gameDir
```

核对部署状态为 `installed` 且每个文件的 `matches` 为真。缺少安装或出现差异时，向用户报告所选目录与文件。采样时将已读到的 Steam 构建号随轨迹保存，摘要按构建选择已核实的招式名称。

## 进入训练，发出第一条指令

1. 执行 `python scripts/lab.py game status --game-dir $gameDir --output-dir $run.FullName`。若 `process` 为空，执行 `python scripts/lab.py game start --game-dir $gameDir --output-dir $run.FullName`。需要干净重启时使用 `game restart`。每种 `game` 命令都会保存查询或操作记录，可用 `--output-dir` 集中保存。
2. 执行 `python scripts/lab.py game train --game-dir $gameDir --timeout 210 --output-dir $run.FullName`。确认 `status=completed`，保留 `result_file` 及同目录的 `ready_trace.json`。里面有双方入场配置和六个持续推进的就绪样本。网络等待或弹窗中断时见[命令速查的恢复步骤](references/commands.md#恢复与结束)。
3. 使用下面的 PowerShell 函数调用 `send`。它为每次操作保留唯一 ID、参数、回执及轨迹，适用于 Windows PowerShell 5 和 PowerShell 7。每次打开新的 shell 时重新载入这个函数和上面的路径变量，继续已有实验时将 `$run` 指向原产物目录。

```powershell
function Send-Lab([string]$op, [hashtable]$payload = @{}, [int]$wait = 15) {
    $id = $op + '-' + [guid]::NewGuid().ToString('N')
    $dir = New-Item -ItemType Directory -Path (Join-Path $run.FullName $id)
    $argsFile = Join-Path $dir.FullName 'args.json'
    if ($steamBuild -and $op -in @('observe', 'sequence', 'play')) {
        if (!$payload.metadata) { $payload.metadata = @{} }
        $payload.metadata.steam_build = $steamBuild
    }
    [IO.File]::WriteAllText($argsFile, (ConvertTo-Json -InputObject $payload -Depth 12))
    $reply = python -X utf8 scripts/lab.py send $op --args-file $argsFile --id $id --bridge-dir $bridge --wait $wait
    $code = $LASTEXITCODE
    $responseFile = Join-Path $bridge "responses/$id.json"
    if (Test-Path -LiteralPath $responseFile) {
        Copy-Item -LiteralPath $responseFile -Destination (Join-Path $dir.FullName 'receipt.json')
        $receipt = Get-Content -LiteralPath (Join-Path $dir.FullName 'receipt.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($receipt.result.trace_file) {
            Copy-Item -LiteralPath (Join-Path $bridge $receipt.result.trace_file) -Destination (Join-Path $dir.FullName 'trace.json')
        }
    }
    if ($code -ne 0) { throw "命令 $id 退出码 $code。请保留回执并查询原命令。$reply" }
    return $receipt
}
```

```powershell
$status = Send-Lab status
$baseline = Send-Lab observe @{ frames = 12 }
```

从 `$status.result.context` 确认 `offline_training=true`、`paused=false`。只观察无需启用控制。若需改变 P2，先保存入场双方配置，再运行以下示例或按[命令速查](references/commands.md)替换角色、输入或目标。示例让经典隆先中立 8 帧，再按前进 8 帧，第 17 帧松开并保持中立 24 帧。

```powershell
$control = Send-Lab control @{ enabled = $true }
$setup = Send-Lab setup @{ character_id = 1; control_type = 0 } 90
$trial = Send-Lab sequence @{
    direction_mode = 'relative_initial'
    steps = @(@{ mask = 0; frames = 8 }, @{ mask = 4; frames = 8 }, @{ mask = 0; frames = 24 })
}
$trace = Join-Path (Join-Path $run.FullName $trial.id) 'trace.json'
python -X utf8 scripts/lab.py report $trace --output (Join-Path $run.FullName 'walk-summary.md')
```

查看角色和模式用 `setup` 的最终双方配置与 HUD，观察方向用 P2 的朝向、回读方向和位移。在输入实验里加入中立对照；查特定招式的输入宽限时，一轮只改一个方向、间隔或按键时长。操作结束时按[恢复与结束](references/commands.md#恢复与结束)还原。

## 写报告

1. 通过 `python -X utf8 scripts/lab.py report <trace.json> --output <摘要.md>` 为每条关键轨迹生成摘要。跨轮次结论用[调查报告模板](assets/experiment-report.md)组织。
2. 实验方法里注明“每轮按脚本记录的战斗更新计帧，从第 1 帧起算”。正文用“帧”写输入间隔、持续时间和首次观察到结果的位置。研究逻辑帧、动作帧或输入采样频率时，写明相应的测量依据。按控制模式解读按键，同一输入位在现代与经典下可以代表不同操作。[玩家术语与证据](references/game-terms.md)
3. 正文说明玩家按了什么、角色做了什么、对手有什么变化。每条结论链接本轮证据。未定名动作可写可观察的方向、位移、生命变化或时序，把动作编号与命令字段放到附录。
