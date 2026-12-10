import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))

from sf6lab.lifecycle import run, WindowsProcesses, PROCESS_SCRIPT
from sf6lab.protocol import make_command, validate_command
from sf6lab.transport import atomic_json


class Clock:
    def __init__(self):
        self.seconds = 0

    def now(self):
        return self.seconds

    def sleep(self, seconds):
        self.seconds += seconds


class FakeProcesses:
    def __init__(self, executable, running=True):
        self.executable = executable
        self.process = {"pid": 100, "path": str(executable), "created_utc_ticks": "1"} if running else None
        self.calls = []
        self.close_exits = True
        self.foreground = False
        self.launch_produces_process = True
        self.reused = False

    def find(self):
        return [dict(self.process)] if self.process else []

    def alive(self, identity):
        if self.reused:
            raise RuntimeError("Process identity changed; refusing to act on reused PID")
        return self.process == identity

    def request_close(self, identity):
        self.calls.append("close")
        if self.close_exits:
            self.process = None
        return {"requested": self.close_exits}

    def terminate(self, identity):
        self.calls.append("terminate")
        self.process = None
        return {"exited": True}

    def launch(self, steam_exe):
        self.calls.append("launch")
        if self.launch_produces_process:
            self.process = {"pid": 101, "path": str(self.executable), "created_utc_ticks": "2"}
        return {"uri": "steam://run/1364780"}

    def foreground_pid(self):
        return self.process["pid"] if self.foreground and self.process else 999


class FakeBridge:
    def __init__(self, directory):
        self.directory = directory
        self.commands = []
        self.responses = {}
        self.silent = set()
        self.failures = {}
        self.stale_first_ping = False
        self.training_ready = True
        self.advancing = True

    def submit(self, command):
        validate_command(command)
        self.commands.append(command)
        operation = command["op"]
        result = {}
        status = "completed"
        error = None
        if operation == "ping" and self.stale_first_ping:
            self.stale_first_ping = False
            status, error = "failed", "startup_stale_command: submit a new ID after startup"
        elif operation in self.failures:
            status, error = self.failures[operation]
        elif operation == "status":
            result = {"context": {"offline_training": self.training_ready, "paused": False}}
        elif operation == "observe":
            result = {"sample_count": 6, "data_quality": "complete", "trace_file": "traces/ready.json"}
            atomic_json(self.directory / result["trace_file"], {
                "samples": [{"callback_tick": i if self.advancing else 1} for i in range(6)]})
        response = {"schema": 1, "id": command["id"], "status": status, "result": result}
        if error:
            response["error"] = error
        if operation not in self.silent:
            self.responses[command["id"]] = response

    def response(self, identifier):
        return self.responses.get(identifier)


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.game = self.root / "game"
        self.game.mkdir()
        (self.game / "StreetFighter6.exe").write_bytes(b"fake")
        self.processes = FakeProcesses(self.game / "StreetFighter6.exe")
        self.bridge = FakeBridge(self.game / "reframework/data/sf6_lab")
        self.clock = Clock()

    def execute(self, action, timeout=20):
        result = run(self.root, action, self.game, timeout=timeout,
                     processes=self.processes, bridge=self.bridge,
                     now=self.clock.now, sleep=self.clock.sleep)
        self.assertEqual(json.loads(Path(result["result_file"]).read_text(encoding="utf-8")), result)
        return result

    def test_new_protocol_operations_accept_only_empty_arguments(self):
        for op in ("flow_status", "flow_probe", "enter_training"):
            validate_command(make_command(op, {}))
            with self.assertRaises(ValueError):
                validate_command(make_command(op, {"arbitrary_method": "run"}))

    def test_stop_cleans_bridge_before_closing_exact_process(self):
        result = self.execute("stop")
        self.assertEqual(result["status"], "completed")
        self.assertEqual([c["op"] for c in self.bridge.commands], ["stop", "control"])
        self.assertEqual(self.bridge.commands[1]["args"], {"enabled": False})
        self.assertEqual(self.processes.calls, ["close"])
        self.assertIsNone(self.processes.process)

    def test_unresponsive_bridge_is_recorded_but_process_can_stop(self):
        self.bridge.silent = {"stop", "control"}
        result = self.execute("stop")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(len([s for s in result["stages"] if s["stage"] == "cleanup_unconfirmed"]), 2)
        self.assertEqual(self.processes.calls, ["close"])

    def test_force_stop_only_after_graceful_wait(self):
        self.processes.close_exits = False
        result = self.execute("stop")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.processes.calls, ["close", "terminate"])
        self.assertGreaterEqual(result["elapsed_seconds"], 5)

    def test_reused_pid_never_gets_close_or_terminate(self):
        self.processes.reused = True
        result = self.execute("stop")
        self.assertEqual(result["status"], "failed")
        self.assertIn("identity changed", result["error"])
        self.assertEqual(self.processes.calls, [])

    def test_start_waits_for_fresh_handshake_after_startup_rejection(self):
        self.processes.process = None
        self.bridge.stale_first_ping = True
        result = self.execute("start")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.processes.calls, ["launch"])
        self.assertEqual([c["op"] for c in self.bridge.commands], ["ping", "ping"])
        self.assertNotEqual(self.bridge.commands[0]["id"], self.bridge.commands[1]["id"])

    def test_process_exists_without_bridge_is_not_ready(self):
        self.bridge.silent = {"ping"}
        result = self.execute("start", timeout=1)
        self.assertEqual(result["status"], "failed")
        self.assertIn("no fresh bridge handshake", result["error"])
        self.assertEqual(len(self.bridge.commands), 1)

    def test_launch_timeout_never_retries_launch(self):
        self.processes.process = None
        self.processes.launch_produces_process = False
        result = self.execute("start", timeout=1)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.processes.calls, ["launch"])

    def test_restart_records_distinct_process_identity(self):
        result = self.execute("restart")
        self.assertEqual(result["status"], "completed")
        self.assertNotEqual(result["old_process"], result["new_process"])
        self.assertEqual(self.processes.calls, ["close", "launch"])

    def test_restart_never_launches_after_stop_consumes_deadline(self):
        self.processes.close_exits = False
        self.bridge.silent = {"stop", "control"}
        result = self.execute("restart", timeout=1)
        self.assertEqual(result["status"], "failed")
        self.assertIn("no launch requested", result["error"])
        self.assertEqual(self.processes.calls, ["close", "terminate"])
        self.assertIsNone(self.processes.process)

    def test_slow_process_lookup_cannot_launch_after_deadline(self):
        self.processes.process = None
        def slow_lookup():
            self.clock.sleep(2)
            return []
        with patch.object(self.processes, "find", side_effect=slow_lookup):
            result = self.execute("start", timeout=1)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.processes.calls, [])

    def test_train_requires_context_and_advancing_observation(self):
        result = self.execute("train")
        self.assertEqual(result["status"], "completed")
        self.assertEqual([c["op"] for c in self.bridge.commands], ["enter_training", "status", "observe"])
        self.assertTrue((Path(result["result_file"]).parent / "ready_trace.json").is_file())
        self.assertTrue(result["all_samples_background"])

    def test_handshake_and_entry_reread_each_denied_id_without_republishing(self):
        denied = set()

        def read(identifier):
            if identifier not in denied:
                denied.add(identifier)
                raise PermissionError(13, "access denied")
            return self.bridge.responses[identifier]

        with patch.object(self.bridge, "response", side_effect=read):
            self.assertEqual(self.execute("start")["status"], "completed")
            self.assertEqual(self.execute("train")["status"], "completed")
        self.assertEqual([c["op"] for c in self.bridge.commands], ["ping", "enter_training", "status", "observe"])
        self.assertEqual(denied, {c["id"] for c in self.bridge.commands})

    def test_persistent_entry_denial_records_bounded_read_attempts(self):
        for timeout, attempts in [(2, 6), (0.08, 2)]:
            with self.subTest(timeout=timeout), patch.object(
                    self.bridge, "response", side_effect=PermissionError(13, "access denied")) as read:
                self.bridge.commands.clear()
                result = self.execute("train", timeout=timeout)
                self.assertEqual(result["status"], "unknown")
                self.assertEqual([c["id"] for c in self.bridge.commands], [result["command_id"]])
                self.assertEqual(read.call_count, attempts)
                for field in [f"attempts={attempts}", "elapsed=", "errno=13", "winerror="]:
                    self.assertIn(field, result["error"])

    def test_train_does_not_accept_stale_callbacks(self):
        self.bridge.advancing = False
        result = self.execute("train")
        self.assertEqual(result["status"], "failed")
        self.assertIn("advancing", result["error"])

    def test_train_unknown_preserves_response_and_never_replays_entry(self):
        self.bridge.failures["enter_training"] = ("unknown", "entry timed out")
        result = self.execute("train")
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["bridge_failure"]["status"], "unknown")
        self.assertEqual([c["op"] for c in self.bridge.commands], ["enter_training"])

    def test_train_no_process_does_not_launch_implicitly(self):
        self.processes.process = None
        result = self.execute("train")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.processes.calls, [])
        self.assertEqual(self.bridge.commands, [])

    def test_malformed_response_after_entry_publication_is_unknown(self):
        with patch.object(self.bridge, "response", side_effect=ValueError("Malformed response")):
            result = self.execute("train")
        self.assertEqual(result["status"], "unknown")
        self.assertEqual([c["op"] for c in self.bridge.commands], ["enter_training"])

    def test_multiple_matching_processes_are_never_stopped(self):
        with patch.object(self.processes, "find", return_value=[self.processes.process, self.processes.process]):
            result = self.execute("stop")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.processes.calls, [])
        self.assertEqual(self.bridge.commands, [])

    def test_entry_without_offline_ready_context_does_not_observe(self):
        self.bridge.training_ready = False
        result = self.execute("train")
        self.assertEqual(result["status"], "failed")
        self.assertEqual([c["op"] for c in self.bridge.commands], ["enter_training", "status"])

    def test_foreground_evidence_does_not_claim_background(self):
        self.processes.foreground = True
        result = self.execute("status")
        self.assertEqual(result["status"], "completed")
        self.assertFalse(result["all_samples_background"])

    def test_unknown_foreground_is_not_background_evidence(self):
        with patch.object(self.processes, "foreground_pid", return_value=None):
            result = self.execute("status")
        self.assertEqual(result["status"], "completed")
        self.assertFalse(result["all_samples_background"])
        self.assertIsNone(result["foreground_samples"][0]["game_is_foreground"])

    def test_status_without_process_does_not_write_game_mailbox(self):
        self.processes.process = None
        result = self.execute("status")
        self.assertEqual(result["status"], "completed")
        self.assertIsNone(result["process"])
        self.assertEqual(self.bridge.commands, [])


@unittest.skipUnless(os.name == "nt", "PowerShell process adapter requires Windows")
class ProcessIdentityTests(unittest.TestCase):
    """Run the actual adapter script against a fake Process, never the OS process list."""

    def inspect_fake(self, property_body, *, exited=False, expected_ticks="637134336000000000"):
        fake_process = r"""
$script:fakeProcess = [pscustomobject]@{
    Id = 123; Handle = [IntPtr]1; HasExited = $false;
    StartTime = [DateTime]::Parse('2020-01-01T00:00:00Z').ToUniversalTime()
}
$script:fakeProcess | Add-Member ScriptProperty MainModule { PROPERTY_BODY }
function Get-Process { param($Id, $Name, $ErrorAction); $script:fakeProcess }
""".replace("PROPERTY_BODY", property_body)
        if exited:
            fake_process += "\n$script:fakeProcess.HasExited = $true\n"
        environment = dict(os.environ)
        environment["SF6_LAB_PROCESS_REQUEST"] = json.dumps({
            "operation": "inspect",
            "identity": {"pid": 123, "path": "C:\\fake\\StreetFighter6.exe",
                         "created_utc_ticks": expected_ticks},
        })
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", fake_process + PROCESS_SCRIPT],
            env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=10,
        )

    def test_exited_process_is_not_identity_mismatch(self):
        completed = self.inspect_fake("throw 'MainModule must not be read'", exited=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIsNone(json.loads(completed.stdout))

    def test_exit_during_module_lookup_is_successful_exit(self):
        completed = self.inspect_fake("$this.HasExited = $true; [pscustomobject]@{ FileName = $null }")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIsNone(json.loads(completed.stdout))

    def test_exception_during_exit_is_successful_exit(self):
        completed = self.inspect_fake("$this.HasExited = $true; throw 'Process exited during module lookup'")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIsNone(json.loads(completed.stdout))

    def test_running_reused_pid_still_fails(self):
        completed = self.inspect_fake("[pscustomobject]@{ FileName = 'C:\\fake\\StreetFighter6.exe' }",
                                      expected_ticks="1")
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("Process identity changed", completed.stderr)

    def test_running_process_with_unreadable_identity_is_not_treated_as_exited(self):
        completed = self.inspect_fake("[pscustomobject]@{ FileName = $null }")
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("Cannot read identity", completed.stderr)


if __name__ == "__main__":
    unittest.main()
