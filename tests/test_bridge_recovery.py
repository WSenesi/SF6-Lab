"""Regression checks for publication outcome and reported evidence quality."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / ".deps/python"))
try:
    from lupa.lua54 import LuaRuntime, lua_type
except ImportError:
    LuaRuntime = None
from sf6lab import protocol, transport
from sf6lab.cli import main
from sf6lab.report import summarize


class BridgeRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="sf6-lab-recovery-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.bridge = transport.Bridge(self.directory)

    def run_cli(self, arguments):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = main(arguments)
        return exit_code, json.loads(stdout.getvalue() or stderr.getvalue())

    def test_unknown_receipt_is_terminal_and_allows_a_new_control_command(self):
        self.bridge.submit(protocol.make_command("sequence", {"steps": [{"mask": 16, "frames": 1}]}, "old"))
        recovered = {"schema": 1, "id": "old", "status": "unknown", "error": "runtime restarted before completion"}
        transport.atomic_json(self.directory / "responses/old.json", recovered)
        self.assertEqual(self.bridge.wait("old", 0.1), recovered)
        exit_code, output = self.run_cli(["result", "old", "--bridge-dir", str(self.directory)])
        self.assertEqual(exit_code, 3)
        self.assertEqual(output, recovered)
        self.bridge.submit(protocol.make_command("stop", {}, "new_stop"))
        self.assertEqual(transport.read_json(self.directory / "command.json")["id"], "new_stop")

    def test_send_wait_returns_unknown_receipt_without_retry(self):
        original_submit = transport.Bridge.submit

        def submit_and_recover(bridge, command):
            submitted = original_submit(bridge, command)
            transport.atomic_json(bridge.directory / "responses" / (command["id"] + ".json"),
                                  {"schema": 1, "id": command["id"], "status": "unknown", "error": "recovered receipt"})
            return submitted

        with patch.object(transport.Bridge, "submit", autospec=True, side_effect=submit_and_recover) as publish:
            exit_code, output = self.run_cli(["send", "ping", "--bridge-dir", str(self.directory),
                                              "--id", "published", "--wait", "0.1"])
        self.assertEqual(publish.call_count, 1)
        self.assertEqual((exit_code, output["status"], output["id"]), (3, "unknown", "published"))

    def test_send_wait_rereads_denied_receipt_without_republishing(self):
        completed = {"schema": 1, "id": "published", "status": "completed"}
        with patch.object(transport.Bridge, "response", side_effect=[
                PermissionError(13, "access denied"), completed]) as read, \
                patch.object(transport, "atomic_json", wraps=transport.atomic_json) as publish:
            code, output = self.run_cli(["send", "sequence", "--bridge-dir", str(self.directory),
                                         "--id", "published", "--wait", "1", "--args",
                                         '{"steps":[{"mask":16,"frames":1}]}'])
        self.assertEqual((code, output), (0, completed))
        self.assertEqual([call.args for call in read.call_args_list], [("published",)] * 2)
        publish.assert_called_once()

    def test_wait_preserves_read_error_and_command_identity(self):
        self.bridge.submit(protocol.make_command("ping", {}, "published"))
        original = (self.directory / "command.json").read_bytes()
        for failure in (OSError("device unavailable"), PermissionError("access denied"), ValueError("malformed response")):
            with self.subTest(error=type(failure).__name__), \
                    patch.object(self.bridge, "response", side_effect=failure), \
                    self.assertRaises(transport.OutcomeUnknown) as raised:
                self.bridge.wait("published", 0.1)
            self.assertEqual(raised.exception.identifier, "published")
            self.assertIs(raised.exception.__cause__, failure)
            self.assertIn(str(failure), str(raised.exception))
        self.assertEqual((self.directory / "command.json").read_bytes(), original)

    def test_cli_post_publication_read_error_is_unknown(self):
        with patch.object(transport.Bridge, "response", side_effect=OSError("read failed after publication")):
            exit_code, output = self.run_cli(["send", "sequence", "--bridge-dir", str(self.directory),
                                              "--id", "published", "--wait", "0.1", "--args",
                                              '{"steps":[{"mask":16,"frames":1}]}'])
        self.assertTrue((self.directory / "command.json").is_file())
        self.assertEqual((exit_code, output["status"], output["id"]), (3, "unknown", "published"))
        self.assertIn("OSError: read failed after publication", output["error"])

    def test_result_malformed_receipt_is_unknown_but_invalid_id_is_rejected(self):
        transport.atomic_json(self.directory / "responses/bad.json", {"schema": 2, "id": "bad", "status": "completed"})
        exit_code, output = self.run_cli(["result", "bad", "--bridge-dir", str(self.directory)])
        self.assertEqual((exit_code, output["status"], output["id"]), (3, "unknown", "bad"))
        self.assertIn("Malformed response", output["error"])
        exit_code, output = self.run_cli(["result", "../bad", "--bridge-dir", str(self.directory)])
        self.assertEqual((exit_code, output["status"]), (2, "failed"))

    def test_missing_result_has_unknown_exit_code(self):
        exit_code, output = self.run_cli(["result", "missing", "--bridge-dir", str(self.directory)])
        self.assertEqual((exit_code, output["status"], output["id"]), (3, "unknown", "missing"))

    def test_pre_publication_failure_stays_failed_and_writes_no_mailbox(self):
        with patch.object(transport, "atomic_json", side_effect=OSError("publication denied")):
            exit_code, output = self.run_cli(["send", "ping", "--bridge-dir", str(self.directory), "--id", "blocked"])
        self.assertEqual((exit_code, output["status"]), (2, "failed"))
        self.assertIn("publication denied", output["error"])
        self.assertFalse((self.directory / "command.json").exists())

    def test_publisher_unlock_failure_after_publication_is_unknown(self):
        original_unlink = Path.unlink
        failed_once = False

        def fail_unlock(path, *args, **kwargs):
            nonlocal failed_once
            if path.name == "controller.lock" and not failed_once:
                failed_once = True
                raise PermissionError("publisher lock removal denied")
            return original_unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", new=fail_unlock):
            exit_code, output = self.run_cli(["send", "ping", "--bridge-dir", str(self.directory), "--id", "published"])
        self.assertTrue(failed_once)
        self.assertEqual(transport.read_json(self.directory / "command.json")["id"], "published")
        self.assertEqual((exit_code, output["status"], output["id"]), (3, "unknown", "published"))
        self.assertIn("publisher lock removal denied", output["error"])

    def test_successful_publication_does_not_unlink_consumed_temporary_file(self):
        original_unlink = Path.unlink

        def reject_temporary_cleanup(path, *args, **kwargs):
            if path.name.endswith(".tmp"):
                raise PermissionError("consumed temporary file must not be cleaned again")
            return original_unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", new=reject_temporary_cleanup):
            exit_code, output = self.run_cli(["send", "ping", "--bridge-dir", str(self.directory), "--id", "published"])
        self.assertEqual((exit_code, output["status"]), (0, "submitted"))
        self.assertEqual(transport.read_json(self.directory / "command.json")["id"], "published")
        self.assertEqual(list(self.directory.glob("*.tmp")), [])

    def test_failed_publication_still_cleans_temporary_file(self):
        with patch.object(transport.os, "replace", side_effect=OSError("replace denied")):
            exit_code, output = self.run_cli(["send", "ping", "--bridge-dir", str(self.directory), "--id", "blocked"])
        self.assertEqual((exit_code, output["status"]), (2, "failed"))
        self.assertFalse((self.directory / "command.json").exists())
        self.assertEqual(list(self.directory.glob("*.tmp")), [])

    def test_invalid_response_status_type_becomes_unknown(self):
        for status in ([], {}, 1, None):
            with self.subTest(status=status):
                transport.atomic_json(self.directory / "responses/bad.json",
                                      {"schema": 1, "id": "bad", "status": status})
                with self.assertRaises(transport.OutcomeUnknown) as raised:
                    self.bridge.wait("bad", 0.1)
                self.assertIsInstance(raised.exception.__cause__, ValueError)
                exit_code, output = self.run_cli(["result", "bad", "--bridge-dir", str(self.directory)])
                self.assertEqual((exit_code, output["status"], output["id"]), (3, "unknown", "bad"))

    @unittest.skipIf(LuaRuntime is None, "lupa unavailable; install the pinned test runtime")
    def test_lua_restart_makes_old_receipts_durable_and_unblocks_python(self):
        for old_state in ("corrupt", "accepted", "running"):
            with self.subTest(old_state=old_state):
                directory = self.directory / old_state
                bridge = transport.Bridge(directory)
                bridge.submit(protocol.make_command("sequence", {"steps": [{"mask": 16, "frames": 1}]}, "old"))
                response_path = directory / "responses/old.json"
                response_path.parent.mkdir()
                old_text = '{"schema":1,"id":"old","status":' if old_state == "corrupt" else json.dumps(
                    {"schema": 1, "id": "old", "status": old_state})
                response_path.write_text(old_text, encoding="utf-8")

                lua = LuaRuntime(unpack_returned_tuples=True)

                def read_file(relative):
                    path = directory / relative.removeprefix("sf6_lab/")
                    return path.read_text(encoding="utf-8") if path.exists() else None

                def parse_json(raw):
                    try:
                        return lua.table_from(json.loads(raw), recursive=True)
                    except json.JSONDecodeError:
                        return None

                def from_lua(value):
                    return {key: from_lua(child) for key, child in value.items()} if lua_type(value) == "table" else value

                def write_file(relative, value):
                    transport.atomic_json(directory / relative.removeprefix("sf6_lab/"), from_lua(value))
                    return True

                lua.globals().fs = lua.table_from({"read": read_file})
                lua.globals().json = lua.table_from({"load_string": parse_json, "dump_file": write_file})
                lua.globals().test_package_path = (ROOT / "mod/reframework/autorun/?.lua").as_posix()
                lua.execute('''
                    package.path = test_package_path .. ";" .. package.path
                    local Runtime = require("sf6_lab.core")
                    local Storage = require("sf6_lab.storage")
                    local store = Storage.new()
                    local runtime = Runtime.new({}, store)
                    runtime:reject_stale(store:read_command())
                ''')

                self.assertEqual(bridge.wait("old", 0.1)["status"], "unknown")
                if old_state == "corrupt":
                    backup = transport.read_json(directory / "backups/old.response.json")
                    self.assertEqual(backup["raw_json"], old_text)
                bridge.submit(protocol.make_command("stop", {}, "new_stop"))
                self.assertEqual(transport.read_json(directory / "command.json")["id"], "new_stop")

    def test_builder_defers_validation_to_one_submission_check(self):
        validate = protocol.validate_command
        with patch.object(protocol, "validate_command", wraps=validate) as builder_check, \
                patch.object(transport, "validate_command", wraps=validate) as submit_check:
            command = protocol.make_command("ping", {}, "once")
            self.assertEqual(builder_check.call_count, 0)
            self.bridge.submit(command)
        self.assertEqual(submit_check.call_count, 1)

    def test_report_displays_quality_and_field_diagnostics(self):
        trace_path = self.directory / "trace.json"
        for quality, diagnostics in (("complete", {}), ("partial", {"p2.vital_new": "field unavailable"}),
                                     ("unavailable", {"p2": "player object unavailable"})):
            with self.subTest(quality=quality):
                transport.atomic_json(trace_path, {"samples": [], "data_quality": quality, "diagnostics": diagnostics})
                report = summarize(trace_path)
                self.assertIn("Data quality: " + quality, report)
                for field, message in diagnostics.items():
                    self.assertIn(field, report)
                    self.assertIn(message, report)
        transport.atomic_json(trace_path, {"samples": []})
        self.assertIn("Data quality: not recorded", summarize(trace_path))

    def test_report_rejects_invalid_quality_contract(self):
        trace_path = self.directory / "trace.json"
        for fields in ({"data_quality": "verified"}, {"data_quality": []}, {"diagnostics": {"p2": 0}}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                transport.atomic_json(trace_path, {"samples": [], **fields})
                summarize(trace_path)


if __name__ == "__main__":
    unittest.main()
