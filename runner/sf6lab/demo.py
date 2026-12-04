"""Run the production Lua command core with a fake game, without loading SF6."""
from __future__ import annotations

from pathlib import Path
import sys
import uuid

from .protocol import make_command
from .report import summarize
from .transport import Bridge, atomic_json, read_json


def run_demo(root: Path, output_dir: Path) -> dict:
    sys.path.insert(0, str(root / ".deps" / "python"))
    try:
        from lupa.lua54 import LuaRuntime, lua_type
    except ImportError as exc:
        raise RuntimeError("Install the test runtime: python -m pip install --target .deps/python -r requirements-test.txt") from exc

    lua = LuaRuntime(unpack_returned_tuples=True)
    paths = [root / "mod/reframework/autorun/?.lua", root / "tests/lua/?.lua"]
    lua.globals().demo_package_path = ";".join(path.as_posix() for path in paths)
    lua.execute('package.path = demo_package_path .. ";" .. package.path')

    def from_lua(value):
        if lua_type(value) != "table":
            return value
        keys = list(value.keys())
        if keys and set(keys) == set(range(1, len(keys) + 1)):
            return [from_lua(value[i]) for i in range(1, len(keys) + 1)]
        return {key: from_lua(value[key]) for key in keys}

    # Each execution has its own mailbox; rerunning does not erase prior evidence.
    run_dir = output_dir.resolve() / ("run_" + uuid.uuid4().hex[:12])
    bridge = Bridge(run_dir / "bridge")
    command = make_command("sequence", {
        "steps": [{"mask": 16, "frames": 2}, {"mask": 0, "frames": 2}],
        "metadata": {"evidence": "mock", "purpose": "Lua scheduling and file protocol demo; no SF6 mechanics"},
    }, "demo_p2_sequence")
    bridge.submit(command)
    lua.globals().demo_command = lua.table_from(read_json(bridge.directory / "command.json"), recursive=True)
    result = from_lua(lua.execute((root / "tests/lua/demo.lua").read_text(encoding="utf-8")))
    if not all(result.get(key) is True for key in ("lua_core_executed", "p1_unchanged", "input_released")):
        raise RuntimeError("Offline Lua demo failed its control ownership checks")
    for identifier, response in result["responses"].items():
        atomic_json(bridge.directory / "responses" / (identifier + ".json"), response)
    for identifier, trace in result["traces"].items():
        atomic_json(bridge.directory / "traces" / (identifier + ".json"), trace)
    response = bridge.wait(command["id"], 1)
    if response["status"] != "completed":
        raise RuntimeError(f"Offline Lua demo failed: {response}")
    trace_path = bridge.directory / "traces" / (command["id"] + ".json")
    trace = read_json(trace_path)
    if len(trace["samples"]) != 4 or [sample["requested_mask"] for sample in trace["samples"]] != [16, 16, 0, 0]:
        raise RuntimeError("Offline Lua demo did not produce the expected four input samples")
    report_path = run_dir / "report.md"
    report_path.write_text(summarize(trace_path, report_path), encoding="utf-8")
    summary = {"status": "completed", "evidence": "mock", "lua_core_executed": True,
               "p1_unchanged": True, "input_released": True, "sample_count": 4,
               "run_dir": str(run_dir), "trace": str(trace_path), "report": str(report_path),
               "limitations": "Fake game adapter; REFramework hooks and SF6 compatibility have not been tested."}
    atomic_json(run_dir / "summary.json", summary)
    return summary
