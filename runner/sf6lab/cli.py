"""CLI: no implicit deployment, game launch, or mutation retries."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

from .protocol import command_id, make_command
from .transport import Bridge, OutcomeUnknown, read_json

ROOT = Path(__file__).resolve().parents[2]


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest="command", required=True)
    deps = sub.add_parser("deps", help="Fetch or verify pinned dependencies")
    deps.add_argument("action", choices=["fetch", "verify"])
    deploy = sub.add_parser("deploy", help="Plan/install/rollback only explicitly requested files")
    deploy.add_argument("action", choices=["plan", "install", "rollback", "status"])
    deploy.add_argument("--game-dir", required=True, type=Path)
    game = sub.add_parser("game", help="Explicit SF6 process lifecycle and native training entry")
    game.add_argument("action", choices=["status", "start", "stop", "restart", "train"])
    game.add_argument("--game-dir", required=True, type=Path)
    game.add_argument("--steam-exe", type=Path)
    game.add_argument("--timeout", type=float, default=120, metavar="SECONDS")
    game.add_argument("--output-dir", type=Path)
    send = sub.add_parser("send", help="Publish one bridge command")
    send.add_argument("op")
    source = send.add_mutually_exclusive_group()
    source.add_argument("--args", default="{}", help="JSON object")
    source.add_argument("--args-file", type=Path)
    send.add_argument("--bridge-dir", type=Path, required=True)
    send.add_argument("--id")
    send.add_argument("--wait", type=float, default=0, metavar="SECONDS")
    get = sub.add_parser("result", help="Read an existing command response")
    get.add_argument("id")
    get.add_argument("--bridge-dir", type=Path, required=True)
    report = sub.add_parser("report", help="Summarize a trace without claiming mechanism validation")
    report.add_argument("trace", type=Path)
    report.add_argument("--output", type=Path)
    demo = sub.add_parser("demo", help="Exercise the Lua core with a fake adapter, never SF6")
    demo.add_argument("--output-dir", type=Path, required=True)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "deps":
            from . import dependencies
            function = dependencies.fetch_dependencies if args.action == "fetch" else dependencies.verify_dependencies
            output = function(ROOT)
        elif args.command == "deploy":
            from . import deployment
            output = getattr(deployment, args.action)(ROOT, args.game_dir)
        elif args.command == "game":
            from .lifecycle import run
            output = run(ROOT, args.action, args.game_dir, steam_exe=args.steam_exe,
                         timeout=args.timeout, output_dir=args.output_dir)
        elif args.command == "send":
            if not math.isfinite(args.wait) or args.wait < 0:
                raise ValueError("--wait must be a finite non-negative number")
            payload = read_json(args.args_file) if args.args_file else json.loads(args.args)
            command = make_command(args.op, payload, args.id)
            bridge = Bridge(args.bridge_dir)
            output = bridge.submit(command)
            if args.wait:
                output = bridge.wait(command["id"], args.wait)
        elif args.command == "result":
            command_id(args.id)
            try:
                output = Bridge(args.bridge_dir).response(args.id)
            except (OSError, ValueError) as exc:
                raise OutcomeUnknown(args.id, f"{type(exc).__name__}: {exc}") from exc
            if output is None:
                output = {"id": args.id, "status": "unknown"}
        elif args.command == "report":
            from .report import summarize
            body = summarize(args.trace, args.output)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(body, encoding="utf-8")
                output = {"report": str(args.output.resolve())}
            else:
                print(body)
                return 0
        else:
            from .demo import run_demo
            output = run_demo(ROOT, args.output_dir)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        if isinstance(output, dict) and output.get("status") == "unknown":
            return 3
        return 1 if isinstance(output, dict) and (
            output.get("status") == "failed" or output.get("verified") is False) else 0
    except OutcomeUnknown as exc:
        print(json.dumps({"id": exc.identifier, "status": "unknown", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 3
    except (ValueError, OSError, RuntimeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
