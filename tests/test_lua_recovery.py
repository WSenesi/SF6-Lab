"""Exercise actual Lua recovery paths with fake game objects and temporary storage."""

import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".deps/python"))
try:
    from lupa.lua54 import LuaRuntime, lua_type
except ImportError:
    LuaRuntime = None


@unittest.skipIf(LuaRuntime is None, "lupa unavailable; install pinned test dependency")
class LuaRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().source_root = ROOT.as_posix()
        self.lua.execute('''
            package.path = source_root .. "/mod/reframework/autorun/?.lua;"
                .. source_root .. "/tests/lua/?.lua;" .. package.path
            Core = require("sf6_lab.core")
            Fake = require("fake_game")
            game, store = Fake.new()
            core = Core.new(game, store)
        ''')

    def install_entry_fixture(self):
        self.lua.execute('''
            entry_logs = {}
            function game:install_hooks(runtime)
                entry_core = runtime
            end

            function store:read_command()
                if startup_read_failure then
                    startup_read_failure = false
                    error("temporary mailbox read failure")
                end

                return mailbox_command
            end

            package.loaded["sf6_lab.game"] = {
                new = function()
                    return game
                end,
            }
            package.loaded["sf6_lab.storage"] = {
                new = function()
                    return store
                end,
            }
            re = {
                on_pre_application_entry = function()
                end,
                on_frame = function(callback)
                    frame_callback = callback
                end,
                on_draw_ui = function(callback)
                    draw_callback = callback
                end,
                on_script_reset = function(callback)
                    reset_callback = callback
                end,
            }
            log = {
                error = function(message)
                    entry_logs[#entry_logs + 1] = message
                end,
            }
            assert(loadfile(source_root .. "/mod/reframework/autorun/sf6_lab.lua"))()
        ''')

    def install_disk_storage(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data_root = Path(temporary.name)
        for name in ("responses", "backups", "traces"):
            (self.data_root / "sf6_lab" / name).mkdir(parents=True)
        self.fail_backups = False
        self.glob_calls = 0

        def read_file(relative):
            path = self.data_root / relative
            return path.read_text(encoding="utf-8") if path.exists() else None

        def parse_json(source):
            value = json.loads(source)
            return self.lua.table_from(value, recursive=True) if isinstance(value, (dict, list)) else value

        def to_python(value):
            if lua_type(value) != "table":
                return value
            keys = list(value.keys())
            if keys and set(keys) == set(range(1, len(keys) + 1)):
                return [to_python(value[index]) for index in range(1, len(keys) + 1)]
            return {key: to_python(value[key]) for key in keys}

        def dump_json(relative, value):
            if self.fail_backups and relative.startswith("sf6_lab/backups/"):
                return False
            path = self.data_root / relative
            path.write_text(json.dumps(to_python(value)), encoding="utf-8")
            return True

        def glob_files(pattern):
            self.glob_calls += 1
            matches = [path.relative_to(self.data_root).as_posix().replace("/", "\\")
                       for path in self.data_root.rglob("*") if path.is_file()]
            return self.lua.table_from([path for path in matches if re.fullmatch(pattern, path)])

        self.lua.globals().fs = self.lua.table_from({"read": read_file, "glob": glob_files})
        self.lua.globals().json = self.lua.table_from({"load_string": parse_json, "dump_file": dump_json})
        self.lua.execute('''
            store = require("sf6_lab.storage").new()
            core = Core.new(game, store)
        ''')

    def test_terminal_receipt_recovers_without_replaying_input(self):
        self.lua.execute('''
            core:set_enabled(true)
            local command = {
                schema = 1,
                id = "terminal",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 1 } } },
            }
            core:submit(command)
            core:before_tick()
            store.fail_writes = true
            core:after_tick()
            assert(core.seen.terminal.status == "completed")
            assert(core.pending_responses.terminal.status == "completed")
            assert(store.responses.terminal.status == "running")
            assert(core:retry_pending_responses().terminal ~= nil)

            store.fail_writes = false
            assert(next(core:retry_pending_responses()) == nil)
            assert(store.responses.terminal.status == "completed")
            assert(next(core.pending_responses) == nil)
            core:submit(command)
            assert(#game.inputs == 1 and game.releases == 1)
        ''')

    def test_missing_receipt_empty_read_dispatches_but_existing_empty_receipt_does_not(self):
        self.install_disk_storage()
        read_file = self.lua.globals().fs.read
        self.lua.globals().fs.read = lambda path: read_file(path) or ""
        self.lua.execute('''
            local response = core:submit({ schema = 1, id = "fresh", op = "status", args = {} })
            assert(response.status == "completed", "missing response must not become unknown")
        ''')
        responses = self.data_root / "sf6_lab/responses"
        self.assertFalse((self.data_root / "sf6_lab/backups/fresh.response.json").exists())
        (responses / "empty.json").write_text("", encoding="utf-8")
        self.lua.execute('''
            core:set_enabled(true)
            local response = core:submit({
                schema = 1,
                id = "empty",
                op = "slots_import",
                args = { slot = 0, inputs = { 16 } },
            })
            assert(response.status == "unknown" and game.imported == 0)
        ''')
        backup = self.data_root / "sf6_lab/backups/empty.response.json"
        self.assertEqual(json.loads(backup.read_text(encoding="utf-8"))["raw_json"], "")

    def test_failed_accepted_receipt_remains_failed_after_storage_recovers(self):
        self.lua.execute('''
            core:set_enabled(true)
            store.fail_writes = true
            local command = {
                schema = 1,
                id = "gate",
                op = "slots_import",
                args = { slot = 0, inputs = { 32 } },
            }
            assert(core:submit(command).status == "failed")
            assert(game.imported == 0 and core.pending_responses.gate.status == "failed")
            store.fail_writes = false
            core:retry_pending_responses()
            core:submit(command)
            assert(store.responses.gate.status == "failed" and game.imported == 0)
        ''')

    def test_retry_attempts_other_receipts_after_one_failure(self):
        self.lua.execute('''
            store.fail_writes = true
            core:respond("blocked", "completed", {})
            core:respond("ready", "completed", {})
            store.fail_writes = false
            local write_response = store.write_response
            function store:write_response(command_id, response)
                if command_id == "blocked" then
                    error("receipt locked")
                end

                return write_response(self, command_id, response)
            end

            local failures = core:retry_pending_responses()
            assert(failures.blocked ~= nil and failures.ready == nil)
            assert(core.pending_responses.blocked ~= nil and core.pending_responses.ready == nil)
            assert(store.responses.ready.status == "completed")
        ''')

    def test_stop_attempts_both_cleanup_actions_and_reports_failure(self):
        self.lua.execute('''
            local stopped = 0
            function game:release_input()
                error("release failed")
            end

            function game:stop_playback()
                stopped = stopped + 1
            end

            local response = core:submit({ schema = 1, id = "stop", op = "stop", args = {} })
            assert(stopped == 1 and response.status == "failed")
            assert(#response.result.cleanup_errors == 1)
            assert(response.result.cleanup_errors[1]:find("release_input", 1, true))
        ''')

    def test_shutdown_cleans_once_and_retains_cleanup_error(self):
        self.install_entry_fixture()
        self.lua.execute('''
            local releases, stops = 0, 0
            function game:release_input()
                releases = releases + 1
            end

            function game:stop_playback()
                stops = stops + 1
            end

            assert(#_G.sf6_lab_shutdown() == 0)
            assert(releases == 1 and stops == 1)
            function game:release_input()
                releases = releases + 1
                error("release failed")
            end

            assert(#_G.sf6_lab_shutdown() == 1)
            assert(releases == 2 and stops == 2 and #entry_logs == 1)
        ''')

    def test_entry_retries_receipts_without_repeating_error_logs(self):
        self.install_entry_fixture()
        self.lua.execute('''
            store.fail_writes = true
            entry_core:respond("pending", "completed", {})
            for _ = 1, 18 do
                frame_callback()
            end

            assert(#entry_logs == 1 and entry_core.pending_responses.pending ~= nil)
            store.fail_writes = false
            for _ = 1, 6 do
                frame_callback()
            end

            assert(next(entry_core.pending_responses) == nil)
            assert(store.responses.pending.status == "completed" and #entry_logs == 1)
        ''')

    def test_startup_read_failure_rejects_old_command_after_recovery(self):
        self.lua.execute('''
            startup_read_failure = true
            mailbox_command = {
                schema = 1,
                id = "old",
                op = "slots_import",
                args = { slot = 0, inputs = { 32 } },
            }
        ''')
        self.install_entry_fixture()
        self.lua.execute('''
            entry_core:set_enabled(true)
            for _ = 1, 6 do
                frame_callback()
            end

            assert(game.imported == 0)
            assert(store.responses.old.error:find("startup_stale_command", 1, true))
        ''')

    def test_startup_recovers_receipts_outside_mailbox_and_does_not_rescan(self):
        self.install_disk_storage()
        responses = self.data_root / "sf6_lab/responses"
        for command_id, status in (("capture_a", "running"), ("status_b", "completed")):
            (responses / f"{command_id}.json").write_text(json.dumps({
                "schema": 1, "id": command_id, "status": status}), encoding="utf-8")
        self.lua.execute('''
            mailbox_command = { schema = 1, id = "status_b", op = "status", args = {} }
        ''')
        self.install_entry_fixture()
        self.assertEqual(json.loads((responses / "capture_a.json").read_text())["status"], "unknown")
        self.assertEqual(json.loads((responses / "status_b.json").read_text())["status"], "completed")
        self.lua.execute('''
            for _ = 1, 18 do
                frame_callback()
            end

            assert(game.imported == 0 and #game.inputs == 0)
        ''')
        self.assertEqual(self.glob_calls, 1)

    def test_corrupt_receipt_backup_failure_preserves_original_until_recovery(self):
        self.install_disk_storage()
        receipt = self.data_root / "sf6_lab/responses/broken.json"
        raw_json = '{"schema": 1, "id": "broken", '
        receipt.write_text(raw_json, encoding="utf-8")
        self.fail_backups = True
        succeeded, _ = self.lua.execute('''
            return pcall(function()
                core:recover_startup({ schema = 1, id = "broken", op = "status", args = {} })
            end)
        ''')
        self.assertFalse(succeeded)
        self.assertEqual(receipt.read_text(encoding="utf-8"), raw_json)
        self.assertFalse((self.data_root / "sf6_lab/backups/broken.response.json").exists())
        self.fail_backups = False
        self.lua.execute('''
            core:recover_startup({ schema = 1, id = "broken", op = "status", args = {} })
        ''')
        recovered = json.loads(receipt.read_text(encoding="utf-8"))
        self.assertEqual(recovered["status"], "unknown")
        backup = json.loads((self.data_root / "sf6_lab/backups/broken.response.json").read_text(encoding="utf-8"))
        self.assertEqual(backup["raw_json"], raw_json)

    def test_context_snapshot_is_reused_only_within_one_callback(self):
        self.lua.execute('''
            local reads = 0
            local read_context = game.context
            function game:context()
                reads = reads + 1
                return read_context(self)
            end

            core:submit({ schema = 1, id = "observe", op = "observe", args = { frames = 2 } })
            reads = 0
            core:before_tick()
            assert(reads == 1)
            core:after_tick()
            assert(reads == 2)
            game.token = "replacement"
            core:before_tick()
            assert(reads == 3 and store.responses.observe.result.reason == "context_lost")
        ''')

    def test_partial_quality_keeps_first_diagnostic_and_unavailable_sample_is_saved(self):
        self.lua.execute('''
            local sample_index = 0
            function game:sample()
                sample_index = sample_index + 1
                return {
                    p1 = { input = 0 },
                    p2 = sample_index == 3 and {} or { input = 0 },
                    diagnostics = { ["p2.vital_new"] = "error " .. sample_index },
                    data_quality = sample_index == 3 and "unavailable" or "partial",
                    input_callbacks = 1,
                }
            end

            core:submit({ schema = 1, id = "quality", op = "observe", args = { frames = 5 } })
            for _ = 1, 3 do
                core:before_tick()
                core:after_tick()
            end

            local response = store.responses.quality
            assert(response.status == "failed" and response.result.reason == "sample_unavailable")
            assert(response.result.data_quality == "unavailable" and response.result.sample_count == 3)
            assert(response.result.diagnostics["p2.vital_new"] == "error 1")
            assert(store.traces.quality.diagnostics["p2.vital_new"] == "error 1")
            assert(#store.traces.quality.samples == 3)
        ''')

    def test_zero_samples_are_unavailable_and_partial_can_complete(self):
        self.lua.execute('''
            core:submit({ schema = 1, id = "zero", op = "observe", args = { frames = 5 } })
            core:stop()
            assert(store.responses.zero.result.sample_count == 0)
            assert(store.responses.zero.result.data_quality == "unavailable")

            local read_sample = game.sample
            function game:sample()
                local sample = read_sample(self)
                sample.data_quality = "partial"
                sample.diagnostics = { ["p1.focus_new"] = "missing" }
                return sample
            end

            core:submit({ schema = 1, id = "partial", op = "observe", args = { frames = 1 } })
            core:before_tick()
            core:after_tick()
            assert(store.responses.partial.status == "completed")
            assert(store.responses.partial.result.data_quality == "partial")
        ''')


if __name__ == "__main__":
    unittest.main()
