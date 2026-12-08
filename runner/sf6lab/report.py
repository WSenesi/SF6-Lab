"""Describe evidence without interpreting uncalibrated counters as game mechanics."""
from __future__ import annotations

import hashlib
import json
import os
from itertools import groupby
from pathlib import Path
from urllib.parse import quote


# Roster names in the pinned SF6_Tools SF6_RecordingSlotManager.lua.
CHARACTERS = {
    1: "隆", 2: "Luke", 3: "Kimberly", 4: "Chun-Li", 5: "Manon", 6: "Zangief",
    7: "JP", 8: "Dhalsim", 9: "Cammy", 10: "Ken", 11: "Dee Jay", 12: "Lily",
    13: "A.K.I.", 14: "Rashid", 15: "Blanka", 16: "Juri", 17: "Marisa",
    18: "Guile", 19: "Ed", 20: "E. Honda", 21: "Jamie", 22: "Akuma", 25: "Sagat",
    26: "M. Bison", 27: "Terry", 28: "Mai", 29: "Elena", 30: "Viper", 31: "Alex",
    32: "英格丽德", 33: "Yasmine",
}
CONTROL_TYPES = {0: "经典", 1: "现代"}
CLASSIC_BUTTONS = {16: "轻拳", 32: "中拳", 64: "重拳", 128: "轻脚", 256: "中脚", 512: "重脚"}
# SF6_Tools func/ComboTrials_D2D.lua raw_get_buttons reads these Modern button bits for every fighter.
MODERN_BUTTONS = {16: "轻攻击", 32: "必杀技键（SP）", 64: "斗气格挡键", 128: "中攻击", 256: "重攻击", 512: "辅助键"}
DIRECTION_MODES = {"absolute": "屏幕方向", "relative_initial": "相对起始朝向", "relative_current": "相对当前朝向"}
TARGET_OUTCOMES = {
    "triggered": "观察到角色切入目标动作",
    "other_action": "观察到其他动作切换，窗口内未切入目标动作",
    "not_observed": "观察窗口内未见角色切入目标动作",
    "inconclusive": "现有采样无法判定角色是否切入目标动作",
}


def _direction(bits: int, relative: bool) -> str:
    vertical = ("", "上", "下", "上和下")[bits & 3]
    horizontal = (("", "前", "后", "前和后") if relative else ("", "右", "左", "左和右"))[bits >> 2]
    return ("向" + horizontal + vertical) if horizontal or vertical else "方向中立"


def _swap_horizontal(bits: int) -> int:
    return (bits & 3) | ((bits & 4) << 1) | ((bits & 8) >> 1)


def _input_label(mask, mode, control, build, *, native=False, facing=None) -> str:
    if type(mask) is not int or mask < 0:
        return "输入未记录"
    bits = mask & 15
    if native:  # The two horizontal bits in pl_input_new are the reverse of public absolute masks.
        bits = _swap_horizontal(bits)
    if not mask:
        return "方向中立，未按键"
    direction = _direction(bits, mode != "absolute")
    if native and bits:
        direction = "屏幕" + direction
    if native and bits & 12 and type(facing) is bool:
        relative = bits if facing else _swap_horizontal(bits)
        direction += "（面向" + ("右" if facing else "左") + "，即" + _direction(relative, True) + "）"
    buttons = CLASSIC_BUTTONS if control == 0 else {}
    if control == 1 and build == "25071972":
        buttons = MODERN_BUTTONS
    keys = [buttons.get(bit, f"按键位 {bit}（键名待核对）") for bit in CLASSIC_BUTTONS if mask & bit]
    if mask >> 10:
        keys.append(f"未识别按键位 {mask & ~1023}")
    return " + ".join([direction, *keys])


def _action_label(action, character, control, build, previous=None) -> str:
    # Ryu's movement was identified by input, facing and displacement in the recorded Classic captures.
    if (build, character, control) == ("25071972", 1, 0):
        if action == 9:
            return "前进"
        if action == 13:
            return "后退"
        if (previous, action) == (9, 11):
            return "前进的后续阶段"
        if (previous, action) == (13, 15):
            return "后退的后续阶段"
    # Pinned TrainingComboTrials_data/command_display/Ingrid.json, actions 605 and 904.
    if build == "25071972" and character == 32:
        if action == 605 and control == 0:
            return "站立中拳"
        if action == 904 and control == 1:
            return "轻版 Sun Shot"
        if (previous, action, control) == (904, 900, 1):
            return "轻版 Sun Shot 的后续阶段"
    return f"动作 {action}（名称待核对）"


def _observations(trace: dict, samples: list, metadata: dict) -> list[str]:
    context = trace.get("initial_context") or {}
    context = context if isinstance(context, dict) else {}
    characters = context.get("character_ids")
    controls = context.get("control_types")
    if not isinstance(characters, list) or len(characters) != 2:
        characters = [None, None]
    if not isinstance(controls, list) or len(controls) != 2:
        controls = [None, None]
    build = str(metadata.get("steam_build", ""))
    lines = []
    for side, (character, control) in enumerate(zip(characters, controls), 1):
        if type(character) is int:
            fighter = CHARACTERS.get(character, f"角色编号 {character}（名称待核对）")
            mode = CONTROL_TYPES.get(control, "控制方式未识别") if type(control) is int else "控制方式未记录"
            lines.append(f"- P{side}　{fighter} · {mode}")
    for side in ("p1", "p2"):
        health = []
        for sample in samples:
            player = sample.get(side) if isinstance(sample, dict) else None
            if isinstance(player, dict) and type(player.get("vital_new")) is int:
                health.append(player["vital_new"])
        if health:
            change = health[-1] - health[0]
            lines.append(f"- {side.upper()} 生命值　首末读数 {health[0]} → {health[-1]}"
                         f"（净变化 {change:+d}），采到的最低值 {min(health)}。")
    # Scripted input, native recording playback and target observation all use P2.
    character, control = characters[1], controls[1]
    player_samples = [s.get("p2") if isinstance(s, dict) else None for s in samples]
    baseline = trace.get("initial_sample")
    first = baseline.get("p2") if isinstance(baseline, dict) else None
    if not isinstance(first, dict) and player_samples:
        first = player_samples[0]
    if isinstance(first, dict) and player_samples and isinstance(player_samples[-1], dict):
        start_x, end_x = first.get("position_x_raw"), player_samples[-1].get("position_x_raw")
        if type(start_x) is int and type(end_x) is int:
            displacement = "起止位置相同"
            if end_x != start_x:
                displacement = "屏幕向右" if end_x > start_x else "屏幕向左"
                facing = first.get("rl_dir")
                if type(facing) is bool and all(isinstance(p, dict) and p.get("rl_dir") is facing for p in player_samples):
                    travel = "向前" if (end_x > start_x) == facing else "向后"
                    displacement = f"{travel}移动（{displacement}）"
            lines.append(f"- P2 水平净位移　{displacement}")
    target = trace.get("target_result")
    if isinstance(target, dict) and isinstance(target.get("target"), dict):
        spec = target["target"]
        name = _action_label(spec.get("action_id"), spec.get("character_id"), control, build)
        outcome = TARGET_OUTCOMES.get(str(target.get("outcome")), "目标判定未记录")
        index = target.get("first_sample_index")
        when = f"，首次在第 {index} 帧" if type(index) is int else ""
        lines.append(f"- P2 的目标　{name}。{outcome}{when}。")

    steps = trace.get("steps")
    shared = isinstance(steps, list) and bool(steps) and isinstance(steps[0], dict) and "p1_mask" in steps[0]
    if shared:
        mode = str(trace.get("direction_mode", "absolute"))
        lines += ["", "## 双方计划输入", "", f"方向基准为{DIRECTION_MODES.get(mode, '未知')}。",
                  "", "| 持续帧数 | P1 | P2 |", "|---:|---|---|"]
        for step in steps:
            labels = [_input_label(step[f"p{i}_mask"], mode, controls[i - 1], build) for i in (1, 2)]
            lines.append(f"| {step['frames']} | {labels[0]} | {labels[1]} |")
    elif isinstance(steps, list) and steps:
        mode = str(trace.get("direction_mode", "absolute"))
        lines += ["", "## P2 计划输入", "", f"方向基准为{DIRECTION_MODES.get(mode, '未知')}。",
                  "", "| 顺序 | 按法 | 持续帧数 |", "|---|---|---:|"]
        for index, step in enumerate(steps, 1):
            if isinstance(step, dict):
                label = _input_label(step.get("mask"), mode, control, build)
                lines.append(f"| {index} | {label} | {step.get('frames', '未记录')} |")

    input_labels = []
    if any(isinstance(s, dict) and "pl_input_new" in s for s in player_samples):
        header = ["| 帧号 | P1 | P2 |", "|---|---|---|"] if shared else ["| 帧号 | 游戏读到的输入 |", "|---|---|"]
        lines += ["", "## 双方实际输入回读" if shared else "## P2 实际输入回读", "", *header]
        for player in player_samples:
            player = player if isinstance(player, dict) else {}
            input_labels.append(_input_label(player.get("pl_input_new"), "absolute", control, build,
                                             native=True, facing=player.get("rl_dir")))
        first_index = 1
        rows = input_labels
        if shared:
            rows = []
            for sample, p2_label in zip(samples, input_labels):
                p1 = (sample.get("p1") or {}) if isinstance(sample, dict) else {}
                p1_label = _input_label(p1.get("pl_input_new"), "absolute", controls[0], build,
                                        native=True, facing=p1.get("rl_dir"))
                rows.append(f"{p1_label} | {p2_label}")
        for label, run in groupby(rows):
            last_index = first_index + sum(1 for _ in run) - 1
            span = str(first_index) if first_index == last_index else f"{first_index}–{last_index}"
            lines.append(f"| {span} | {label} |")
            first_index = last_index + 1
    elif samples:
        lines += ["", "P2 的实际输入未记录。"]
    events = trace.get("action_events")
    if isinstance(events, list) and events:
        lines += ["", "## P2 动作变化", ""]
        for event in events:
            if isinstance(event, dict) and event.get("kind") in {"action_changed", "same_action_frame_reset_candidate"}:
                label = _action_label(event.get("action_id"), character, control, build, event.get("from_action_id"))
                change = "进入" if event["kind"] == "action_changed" else "动作帧读数回落，可能重新开始"
                index = event.get("sample_index")
                during = f"输入为「{input_labels[index - 1]}」，" if type(index) is int and 1 <= index <= len(input_labels) else ""
                when = f"第 {index} 帧" if type(index) is int else "帧号未记录"
                lines.append(f"- {when}　{during}{change}{label}。")
    if build == "25071972" and character == 32 and (events or target):
        commands = ("https://github.com/Wael3rd/SF6_Tools/blob/c7c72b6eef0c402d91158732818de7e4106a1975/"
                    "reframework/data/TrainingComboTrials_data/command_display/Ingrid.json")
        lines += ["", f"英格丽德的按键和招式名称依据[该版本的动作指令对照]({commands})"
                      "及[卡普空招式与帧数表](https://www.streetfighter.com/6/zh-hans/character/ingrid/frame)。"]
    if build == "25071972" and control == 1 and (steps or input_labels):
        buttons = ("https://github.com/Wael3rd/SF6_Tools/blob/c7c72b6eef0c402d91158732818de7e4106a1975/"
                   "reframework/autorun/func/ComboTrials_D2D.lua#L299")
        lines += ["", f"现代按键按该构建所用的 [SF6_Tools 输入对照表]({buttons})解读。"]
    return lines


def summarize(trace_path: Path, report_path: Path | None = None) -> str:
    raw = trace_path.read_bytes()
    trace = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(trace, dict):
        raise ValueError("Expected a trace object")
    samples = trace.get("samples")
    # Native JSON can encode an empty Lua table as null (or {} in older traces).
    # Keep a missing samples field invalid; it does not establish an empty capture.
    if (samples is None and "samples" in trace) or samples == {}:
        samples = []
    if not isinstance(samples, list):
        raise ValueError("Expected a trace object containing a samples array")
    metadata = trace.get("metadata", {})
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, dict):
        raise ValueError("Trace metadata must be an object")
    data_quality = trace.get("data_quality")
    if data_quality is not None and (
            not isinstance(data_quality, str) or data_quality not in {"complete", "partial", "unavailable"}):
        raise ValueError("Trace data_quality must be complete, partial, or unavailable")
    diagnostics = trace.get("diagnostics", {})
    if diagnostics is None:
        diagnostics = {}
    if not isinstance(diagnostics, dict) or not all(
            isinstance(field, str) and isinstance(message, str) for field, message in diagnostics.items()):
        raise ValueError("Trace diagnostics must map field names to messages")
    # Runtime provenance takes priority over caller-supplied experiment metadata.
    evidence = trace.get("evidence", metadata.get("evidence", "unverified-runtime"))
    lines = ["# SF6 训练实验记录", ""]
    source = {"mock": "离线模拟", "unverified-runtime": "运行时观测，机制解释待验证"}.get(str(evidence), str(evidence))
    quality = {"complete": "完整", "partial": "部分字段缺失", "unavailable": "不可用"}.get(data_quality, "未记录")
    update = "模拟战斗更新" if evidence == "mock" else "战斗更新"
    lines += [f"- 证据来源　{source}", f"- 实验方法　脚本每记录一次{update}计 1 帧，从第 1 帧起编号。",
              f"- 实际记录　{len(samples)} 帧，数据质量{quality}。"]
    if trace.get("reason") and trace["reason"] != "completed":
        lines.append(f"- 实验结束原因　{trace['reason']}")
    lines += _observations(trace, samples, metadata)
    trace_file = trace_path.resolve()
    report_dir = report_path.resolve().parent if report_path else Path.cwd()
    try:
        trace_link = quote(Path(os.path.relpath(trace_file, report_dir)).as_posix())
    except ValueError:  # Windows volumes have no relative path between them.
        trace_link = trace_file.as_uri()
    lines += ["", "<details>", "<summary>原始字段、采样质量与文件校验</summary>", "", f"- Evidence: {evidence}",
             f"- Trace: [原始轨迹]({trace_link})", f"- SHA-256: {hashlib.sha256(raw).hexdigest()}",
             f"- Samples: {len(samples)}",
             f"- Data quality: {data_quality if data_quality is not None else 'not recorded'}",
             "", "## Diagnostics", "",
             "```json\n" + json.dumps(diagnostics, ensure_ascii=False, indent=2) + "\n```"
             if diagnostics else "None recorded.",
             "", "## Metadata", "", "```json",
             json.dumps(metadata, ensure_ascii=False, indent=2), "```", "",
             "## Completion", "", "```json",
             json.dumps({k: v for k, v in trace.items() if k not in {"samples", "metadata", "data_quality", "diagnostics"}},
                        ensure_ascii=False, indent=2), "```", "", "</details>", ""]
    return "\n".join(lines)
