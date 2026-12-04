"""Bounded process control and training entry through the existing local bridge."""
from __future__ import annotations

from datetime import datetime, timezone
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import time
import uuid

from .protocol import make_command, TERMINAL
from .transport import Bridge, OutcomeUnknown, atomic_json, read_json


# The request is data in an environment variable, never interpolated shell code.
PROCESS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$request = ConvertFrom-Json $env:SF6_LAB_PROCESS_REQUEST
function Read-Identity($process) {
    try {
        $retainedHandle = $process.Handle
        if ($process.HasExited) { return $null }
        $created = [string]$process.StartTime.ToUniversalTime().Ticks
        $path = $process.MainModule.FileName
        if ($process.HasExited) { return $null }
        if ([string]::IsNullOrEmpty($path) -or [string]::IsNullOrEmpty($created)) {
            throw 'Cannot read identity of a running process'
        }
        @{ pid = $process.Id; path = $path; created_utc_ticks = $created }
    } catch {
        if ($process.HasExited) { return $null }
        throw
    }
}
if ($request.operation -eq 'find') {
    $identities = @(Get-Process -Name StreetFighter6 -ErrorAction SilentlyContinue |
        ForEach-Object {
            $identity = Read-Identity $_
            if ($null -ne $identity) { $identity }
        })
    ConvertTo-Json -InputObject $identities -Compress
    exit
}
$process = Get-Process -Id $request.identity.pid -ErrorAction SilentlyContinue
if ($null -eq $process) { 'null'; exit }
$actual = Read-Identity $process
if ($null -eq $actual) { 'null'; exit }
if (-not [string]::Equals($actual.path, $request.identity.path,
        [System.StringComparison]::OrdinalIgnoreCase) -or
        $actual.created_utc_ticks -ne $request.identity.created_utc_ticks) {
    throw 'Process identity changed; refusing to act on reused PID'
}
try {
    switch ($request.operation) {
        'inspect' { ConvertTo-Json -InputObject $actual -Compress }
        'close' { @{ requested = $process.CloseMainWindow() } | ConvertTo-Json -Compress }
        'terminate' {
            $process.Kill()
            @{ exited = $process.WaitForExit(5000) } | ConvertTo-Json -Compress
        }
        default { throw 'Unknown process operation' }
    }
} catch {
    if ($process.HasExited) { 'null'; exit }
    throw
}
"""


class WindowsProcesses:
    """Windows process operations; no keyboard, mouse or window activation."""

    def __init__(self, executable: Path):
        if os.name != "nt":
            raise RuntimeError("Game process control requires Windows")
        self.executable = executable
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.GetForegroundWindow.restype = ctypes.c_void_p
        self.user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]

    def _request(self, operation, identity=None):
        environment = dict(os.environ)
        environment["SF6_LAB_PROCESS_REQUEST"] = json.dumps({
            "operation": operation, "identity": identity,
        })
        try:
            completed = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", PROCESS_SCRIPT],
                env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW, timeout=15,
            )
        except subprocess.SubprocessError as error:
            raise RuntimeError(f"Windows process operation could not complete: {error}") from error
        if completed.returncode:
            raise RuntimeError(completed.stderr.strip() or "Windows process operation failed")
        return json.loads(completed.stdout)

    def find(self):
        expected = os.path.normcase(str(self.executable))
        return [item for item in self._request("find")
                if os.path.normcase(item["path"]) == expected]

    def alive(self, identity):
        return self._request("inspect", identity) is not None

    def request_close(self, identity):
        return self._request("close", identity)

    def terminate(self, identity):
        return self._request("terminate", identity)

    def launch(self, steam_exe=None):
        if steam_exe is None:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                steam_exe = Path(winreg.QueryValueEx(key, "SteamExe")[0])
        steam_exe = Path(steam_exe).resolve(strict=True)
        if not steam_exe.is_file():
            raise ValueError("Steam executable is not a file")
        startup = subprocess.STARTUPINFO()
        startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
        subprocess.Popen([str(steam_exe), "steam://run/1364780"],
                         creationflags=subprocess.CREATE_NO_WINDOW, startupinfo=startup,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"steam_exe": str(steam_exe), "uri": "steam://run/1364780"}

    def foreground_pid(self):
        owner = ctypes.c_ulong()
        self.user32.GetWindowThreadProcessId(self.user32.GetForegroundWindow(), ctypes.byref(owner))
        return owner.value or None


def run(root: Path, action: str, game_dir: Path, *, steam_exe=None, timeout=120.0,
        output_dir=None, processes=None, bridge=None, now=time.monotonic, sleep=time.sleep):
    """Run one explicit lifecycle action and persist its result, including failures."""
    if action not in {"status", "start", "stop", "restart", "train"}:
        raise ValueError("Unknown game action")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be positive and finite")
    game = Path(game_dir).resolve(strict=True)
    executable = game / "StreetFighter6.exe"
    if not executable.is_file():
        raise ValueError("Target must contain StreetFighter6.exe")
    run_id = uuid.uuid4().hex
    destination = Path(output_dir or Path(root) / "artifacts" / "lifecycle") / run_id
    destination.mkdir(parents=True)
    output = destination / "result.json"
    started = now()
    result = {
        "schema": 1, "id": run_id, "action": action, "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(), "game_dir": str(game),
        "stages": [], "foreground_samples": [], "computer_use": False,
        "result_file": str(output),
    }
    sources = sorted((Path(root) / "mod").rglob("*.lua"))
    sources += [path for path in [Path(root) / "dependency-lock.json"] if path.is_file()]
    result["source_hashes"] = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sources
    }
    process_api = processes or WindowsProcesses(executable)
    mailbox = bridge or Bridge(game / "reframework" / "data" / "sf6_lab")
    identity = None
    deadline = started + timeout

    def save():
        result["elapsed_seconds"] = now() - started
        atomic_json(output, result)

    def stage(name, **details):
        result["stages"].append({"stage": name, "seconds": now() - started, **details})
        save()

    def sample_foreground():
        if identity:
            foreground_pid = process_api.foreground_pid()
            result["foreground_samples"].append({
                "seconds": now() - started,
                "game_is_foreground": None if foreground_pid is None else foreground_pid == identity["pid"],
            })

    def remaining():
        return max(0, deadline - now())

    def find_one():
        matches = process_api.find()
        if len(matches) > 1:
            raise RuntimeError("Multiple SF6 processes match the executable; refusing ambiguous control")
        return matches[0] if matches else None

    def await_response(command, seconds):
        mailbox.submit(command)
        stage("command_submitted", command=command)
        limit = now() + seconds
        while True:
            sample_foreground()
            try:
                response = mailbox.response(command["id"])
            except (OSError, ValueError) as error:
                raise OutcomeUnknown(command["id"], f"response unreadable: {error}") from error
            if response and response["status"] in TERMINAL:
                stage("command_result", response=response)
                return response
            if now() >= limit:
                raise OutcomeUnknown(command["id"], "lifecycle response deadline elapsed")
            sleep(min(0.1, limit - now()))

    def command(operation, args, seconds=None):
        response = await_response(make_command(operation, args),
                                  remaining() if seconds is None else min(seconds, remaining()))
        if response["status"] != "completed":
            result["bridge_failure"] = response
            if response["status"] == "unknown":
                raise OutcomeUnknown(response["id"], response.get("error", "native result unknown"))
            raise RuntimeError(response.get("error", f"{operation} failed"))
        return response

    def stop_process():
        nonlocal identity
        identity = find_one()
        result["old_process"] = identity
        if identity is None:
            stage("already_stopped")
            return
        stage("stopping", process=identity)
        for operation, args in (("stop", {}), ("control", {"enabled": False})):
            try:
                command(operation, args, 3)
            except (OSError, ValueError, RuntimeError, TimeoutError) as error:
                stage("cleanup_unconfirmed", operation=operation, error=str(error))
        if not process_api.alive(identity):
            stage("process_exited")
            return
        stage("close_requested", response=process_api.request_close(identity))
        grace = now() + min(5, remaining())
        while process_api.alive(identity) and now() < grace:
            sample_foreground()
            sleep(min(0.2, grace - now()))
        if process_api.alive(identity):
            stage("terminate_requested", response=process_api.terminate(identity))
        if process_api.alive(identity):
            raise RuntimeError("Target process did not exit")
        stage("process_exited")

    def start_process():
        nonlocal identity
        if remaining() <= 0:
            raise RuntimeError("Lifecycle deadline elapsed before startup; no launch requested")
        identity = find_one()
        if identity is None:
            if remaining() <= 0:
                raise RuntimeError("Lifecycle deadline elapsed before startup; no launch requested")
            stage("launch_requested", launch=process_api.launch(steam_exe))
            while identity is None and remaining() > 0:
                sleep(min(0.25, remaining()))
                identity = find_one()
        if identity is None:
            raise RuntimeError("Steam launch did not produce the configured SF6 process before timeout")
        result["new_process"] = identity
        stage("process_found", process=identity)
        pending_ping = None
        while remaining() > 0:
            if not process_api.alive(identity):
                raise RuntimeError("SF6 exited before the bridge became ready")
            sample_foreground()
            if pending_ping is None:
                pending_ping = make_command("ping", {})
                try:
                    mailbox.submit(pending_ping)
                except RuntimeError as error:
                    if not str(error).startswith("Unacknowledged command "):
                        raise
                    pending_ping = None
            if pending_ping:
                try:
                    response = mailbox.response(pending_ping["id"])
                except (OSError, ValueError) as error:
                    raise OutcomeUnknown(pending_ping["id"], f"response unreadable: {error}") from error
                if response and response["status"] in TERMINAL:
                    stage("handshake_result", response=response)
                    if response["status"] == "completed":
                        stage("bridge_ready")
                        return
                    if response.get("error", "").startswith("startup_stale_command"):
                        pending_ping = None
                    else:
                        raise RuntimeError(response.get("error", "Bridge handshake failed"))
            sleep(min(0.2, remaining()))
        raise RuntimeError("SF6 is running but no fresh bridge handshake completed before timeout")

    save()
    try:
        if action == "status":
            identity = find_one()
            result["process"] = identity
            if identity:
                sample_foreground()
                result["bridge_status"] = command("status", {}, 5)
        elif action == "stop":
            stop_process()
        elif action in {"start", "restart"}:
            if action == "restart":
                stop_process()
            start_process()
        else:
            identity = find_one()
            if identity is None:
                raise RuntimeError("SF6 is not running; use game start first")
            result["process"] = identity
            result["entry"] = command("enter_training", {})
            snapshot = command("status", {})
            result["training_status"] = snapshot
            context = snapshot.get("result", {}).get("context", {})
            if context.get("offline_training") is not True or context.get("paused") is not False:
                raise RuntimeError("Training entry returned without an unpaused offline training context")
            observation = command("observe", {"frames": 6})
            result["observation"] = observation
            measured = observation.get("result", {})
            if measured.get("sample_count") != 6 or not measured.get("trace_file"):
                raise RuntimeError("Training entry did not produce six readable observation samples")
            trace = read_json(mailbox.directory / measured["trace_file"])
            atomic_json(destination / "ready_trace.json", trace)
            samples = trace.get("samples") or []
            ticks = [sample.get("callback_tick") for sample in samples]
            if (len(samples) != 6 or any(not isinstance(tick, (int, float)) for tick in ticks)
                    or ticks[-1] <= ticks[0] or measured.get("data_quality") == "unavailable"):
                raise RuntimeError("Training observation lacks advancing readable battle samples")
            stage("training_ready")
        result["status"] = "completed"
    except OutcomeUnknown as error:
        result.update(status="unknown", error=str(error), command_id=error.identifier)
    except (OSError, ValueError, RuntimeError, TimeoutError) as error:
        result.update(status="failed", error=str(error))
    finally:
        samples = result["foreground_samples"]
        result["all_samples_background"] = bool(samples) and all(x["game_is_foreground"] is False for x in samples)
        save()
    return result
