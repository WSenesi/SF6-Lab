"""Validate commands before they cross the process boundary."""
from __future__ import annotations

import json
import re
import uuid

ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
OPERATIONS = {
    "ping", "status", "observe", "sequence", "slots_export",
    "slots_import", "play", "setting_guard", "stop", "control", "setup",
    "flow_status", "flow_probe", "enter_training",
}
TERMINAL = {"completed", "failed", "unknown"}
MAX_COMMAND_BYTES = 1024 * 1024


def command_id(value: str) -> str:
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("Command ID must be 1–64 ASCII letters, digits, '_' or '-'")
    return value


def integer(value, name, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer in {minimum}..{maximum}")
    return value


def input_mask(value):
    integer(value, "mask", 0, 1023)
    if value & 3 == 3 or value & 12 == 12:
        raise ValueError("Opposing directions are not allowed")
    return value


def validate_command(command: dict) -> dict:
    if (not isinstance(command, dict) or type(command.get("schema")) is not int
            or command.get("schema") != 1):
        raise ValueError("Expected command schema 1")
    if set(command) != {"schema", "id", "op", "args"}:
        raise ValueError("Command must contain only schema, id, op, args")
    command_id(command.get("id"))
    op = command.get("op")
    if op not in OPERATIONS:
        raise ValueError(f"Unknown operation: {op}")
    args = command.get("args")
    if not isinstance(args, dict):
        raise ValueError("args must be an object")
    allowed = {
        "ping": set(), "status": set(), "stop": set(),
        "flow_status": set(), "flow_probe": set(), "enter_training": set(),
        "control": {"enabled"},
        "setup": {"character_id", "control_type", "color_id", "costume_id"},
        "observe": {"frames", "metadata", "capture_boxes"},
        "sequence": {"steps", "metadata", "direction_mode", "target_action", "capture_boxes"},
        "slots_export": {"slot"}, "slots_import": {"slot", "inputs"},
        "play": {"slot", "frames", "metadata"},
        "setting_guard": {"value"},
    }[op]
    if set(args) - allowed:
        raise ValueError(f"Unexpected {op} arguments: {sorted(set(args) - allowed)}")
    if "capture_boxes" in args and type(args["capture_boxes"]) is not bool:
        raise ValueError("capture_boxes must be a boolean")
    if "metadata" in args and not isinstance(args["metadata"], dict):
        raise ValueError("metadata must be an object")
    if op == "control" and type(args.get("enabled")) is not bool:
        raise ValueError("enabled must be a boolean")
    if op == "setup":
        if not args:
            raise ValueError("setup requires at least one field")
        for field, value in args.items():
            integer(value, field, 0, 1 if field == "control_type" else 2**31 - 1)
    if op in {"observe", "play"}:
        integer(args.get("frames"), "frames", 1, 3600)
    if op in {"slots_export", "slots_import", "play"}:
        integer(args.get("slot"), "slot", 0, 7)
    if op == "setting_guard":
        integer(args.get("value"), "value", 0, 2**31 - 1)
    if op == "slots_import":
        masks = args.get("inputs")
        if not isinstance(masks, list) or not 1 <= len(masks) <= 3600:
            raise ValueError("inputs must contain 1..3600 absolute masks")
        for value in masks:
            input_mask(value)
    if op == "sequence":
        direction_mode = args.get("direction_mode", "absolute")
        if not isinstance(direction_mode, str) or direction_mode not in {
                "absolute", "relative_initial", "relative_current"}:
            raise ValueError("direction_mode must be absolute, relative_initial, or relative_current")
        if "target_action" in args:
            target = args["target_action"]
            if not isinstance(target, dict) or set(target) != {"character_id", "action_id"}:
                raise ValueError("target_action must contain only character_id and action_id")
            integer(target["character_id"], "character_id", 0, 2**31 - 1)
            integer(target["action_id"], "action_id", 0, 2**31 - 1)
        steps = args.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 3600:
            raise ValueError("steps must contain 1..3600 steps")
        total = 0
        shared = isinstance(steps[0], dict) and "p1_mask" in steps[0]
        keys = {"p1_mask", "p2_mask", "frames"} if shared else {"mask", "frames"}
        for step in steps:
            if not isinstance(step, dict) or set(step) != keys:
                raise ValueError(f"Each step must contain {sorted(keys)}")
            for key in keys - {"frames"}:
                input_mask(step[key])
            total += integer(step["frames"], "frames", 1, 3600)
        if total > 3600:
            raise ValueError("A sequence may last at most 3600 input samples")
    try:
        encoded = json.dumps(command, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("Command must be finite, UTF-8 JSON data") from exc
    if len(encoded) > MAX_COMMAND_BYTES:
        raise ValueError("Command exceeds the runtime's 1 MiB limit")
    return command


def make_command(op: str, args: dict, identifier: str | None = None) -> dict:
    """Build an envelope; Bridge.submit validates the complete outgoing command."""
    return {"schema": 1, "id": uuid.uuid4().hex if identifier is None else identifier,
            "op": op, "args": args}
