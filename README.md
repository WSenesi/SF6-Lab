# SF6-Lab

简体中文 · [English](README.en.md)

SF6 本地训练实验工具：AI 提交实验命令，游戏内 Lua 负责输入执行与状态采样，外部程序整理结果。无人值守实验默认允许 AI 控制双方；用户明确参与或亲自验证时，AI 仅控制 P2，P1 交给用户。`sequence` 支持共享时间线和双方逐帧回读；旧格式仍只写 P2。

运行实验或分析已有轨迹，从 [sf6-training-lab 操作 skill](skills/sf6-training-lab/SKILL.md) 开始。它包含从启动到还原的命令、角色与输入速查，以及[调查报告模板](skills/sf6-training-lab/assets/experiment-report.md)。

实际使用的硬性验收条件是**不依赖 Computer Use，不抢占用户桌面操作**。当前最小目标包括输入与绝对／相对方向回读、构造序列与招式结果、无人值守角色／控制类型切换，以及报告所需结构化数据，详见[验收目标与当前差距](docs/validation.md#当前验证范围)。

可将本仓库克隆到任意目录，直接作为 AI 工作区打开。本文命令从含有 `scripts/lab.py` 的仓库根目录运行。源码和实验定义保存在仓库中，部署脚本将游戏端副本安装到本机 SF6 目录。维护工具时请先读 [AGENTS.md](AGENTS.md)。

## 当前交付边界

后台控制启停、序列、采样、释放和目标动作回读已实测。P2 换人和经典／现代切换已经通过英格丽德和隆的后台往返验证。右朝向端到端输入与报告所需的完整环境数据仍待补齐。

已完成状态读取、P2 短序列与释放、录制槽导出、防御参数写入后恢复，以及正式副本的正常启动加载。现已增加进程启停、启动流程探针和显式入训练命令；脚本在游戏内部导航，结果以训练配置核对和连续采样为准。各项能力的实机覆盖和复验步骤见[验证记录](docs/validation.md)。离线模拟产物标明 `mock`。

首版提供以下命令能力，准确字段见[协议](docs/protocol.md)：

- 读取桥接状态；有界采样双方输入、动作及可访问状态。
- 通过本地命令启用或关闭 P2 控制；执行绝对方向或相对前后方向序列，保持、释放和停止。
- 记录序列前基线、计划与实际输入、动作事件，以及指定目标动作的观察结果。
- 导出原生录制槽，把输入预设写入已有容量的槽，选择一个槽进行有界播放。
- 设置经运行时校验的防御类型；记录修改前后值。
- 用 `setup` 选择 P2 角色和控制类型，回读训练菜单、战斗描述符、实际角色和双方 HUD 图标。
- 下载并校验固定版本依赖；生成部署计划、安装清单与可撤销备份。
- 自动关闭、启动和重开指定 SF6；新 ID 握手后可请求进入离线训练，保存阶段、耗时、配置和就绪样本。

原生录制回放与直接 P2 输入互斥。脚本默认关闭控制；通过 `control` 命令启用后，仍须确认离线训练上下文才允许改变游戏状态。训练录制槽容量不足时拒绝导入，不自动进入录制模式，以免改变 P1 的控制归属。

## 无人值守启动

Steam 已登录且脚本已部署时，从本仓库根执行。`--game-dir` 由调用方明确提供；下面的 `restart` 关闭旧游戏并启动新进程，`train` 等待并完成游戏内导航及就绪检查。

```powershell
$gameDir = "<本机 SF6 根目录>"
python scripts/lab.py game restart --game-dir $gameDir
if ($LASTEXITCODE -eq 0) {
    python scripts/lab.py game train --game-dir $gameDir --timeout 210
}
python scripts/lab.py game stop --game-dir $gameDir
```

结果保存在 `artifacts/lifecycle/<任务ID>/`。进入训练后控制仍关闭，按实验需要发送 `control` 启用 P2。`unknown` 保留最后阶段，不自动重放导航或重启；使用 `game status` 和 `flow_status` 检查，或明确执行 `game stop` 结束本轮。部署更新可在停止与启动之间执行，完整命令见[部署说明](docs/deployment.md#自动启停与进入训练)。

## 离线快速开始

使用 Python 3.11 或以上版本，在本仓库根执行。控制程序仅依赖 Python 标准库；离线 Lua 测试与 Demo 另外使用 `lupa`。

从完整仓库运行下面的脚本入口，CLI 会从仓库读取 `mod/`、依赖锁和测试资源。

```powershell
python scripts/lab.py deps fetch
python scripts/lab.py deps verify
python -m pip install --target .deps/python -r requirements-test.txt
python -m unittest discover -s tests -v
python scripts/lab.py demo --output-dir artifacts/demo
```

`deps fetch` 下载固定版本文件并校验哈希，不安装到游戏。`demo` 运行真实 Lua 命令状态机和假游戏适配器，演示命令、P2 输入序列、采样和报告流程；假适配器不模拟 SF6 的判定与动作机制。

每次 Demo 创建独立的 `artifacts/demo/run_<id>/`，其中 `summary.json` 保存检查结果，`report.md` 是报告，`bridge/` 保存命令、响应和原始轨迹。预期得到 4 条样本，输入为 `16, 16, 0, 0`；P1 假对象保持原值，结束后 P2 输入释放。

实机连接使用相同 CLI，部署步骤见[部署文档](docs/deployment.md)。例如实验定义 [p2-light-punch.json](experiments/p2-light-punch.json)包含“中立 → 轻拳 → 释放”的输入参数；部署和实机校准完成后才能将其作为游戏输入发送。运行 `python scripts/lab.py --help` 查看入口。

## 阅读入口

| 任务 | 文档 |
|---|---|
| 了解本地程序与游戏脚本怎样协作 | [架构与数据流](docs/architecture.md) |
| 安装依赖、预览部署、安装或撤销 | [部署](docs/deployment.md) |
| 调研基础测试时的自动关闭、重开与进入训练 | [自动启停与入训练研究](docs/lifecycle-research.md) |
| 接入新的 AI 工具或编写实验命令 | [命令协议](docs/protocol.md) |
| 编写 Lua、审查命名或配置编辑器注解 | [Lua 编写规范](docs/coding-style.md) |
| 运行离线检查、准备实机验收 | [验证](docs/validation.md) |
| 查第三方来源与许可 | [第三方说明](THIRD_PARTY_NOTICES.md) |

SF6-Lab 的原创代码和文档采用 [MIT 许可证](LICENSE)。第三方组件及改编部分的署名与许可见[第三方说明](THIRD_PARTY_NOTICES.md)。

文档以中文为默认版本，英文译本位于 `docs/en/`，同一主题使用相同文件名。功能变更时，在同一次修改中同步两版的命令示例、协议限制与实机验证范围。

## 使用原则

每项实验保留游戏版本、工具与依赖版本、角色及控制类型、训练设置、输入预设、采样结果。执行命令超时表示结果未知，不能自动重复同一个游戏变更；先查询状态，再决定停止或重新发起。

报告以脚本记录的战斗更新计帧。`frames` 指输入的持续帧数或观察窗口长度。研究 SF6 逻辑帧、角色动作帧或输入采样频率时需分别核对时钟，当前尚未完成战斗更新与游戏逻辑帧的实机标定。项目不提供完整战斗单步、状态回滚或通用训练菜单自动化。

工作区中的 `artifacts/` 保存生成数据，`.deps/` 保存下载依赖，`.local/` 保存机器配置；这些目录均不纳入本仓库版本控制。不要将游戏本体或完整资源包放入仓库。
