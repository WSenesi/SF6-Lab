"""Execute the real Lua state machine against a fake game; not SF6 validation."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".deps" / "python"))
try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


@unittest.skipIf(LuaRuntime is None, "lupa unavailable; install pinned offline test dependency")
class LuaRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        paths = [ROOT / "mod/reframework/autorun/?.lua", ROOT / "tests/lua/?.lua"]
        self.lua.globals().test_package_path = ";".join(p.as_posix() for p in paths)
        self.lua.execute('package.path = test_package_path .. ";" .. package.path')
        self.lua.execute('''
            Core = require("sf6_lab.core")
            Fake = require("fake_game")
            game, store = Fake.new()
            core = Core.new(game, store)
        ''')

    def check(self, source):
        self.lua.execute(source)

    def test_sequence_timing_release_and_p1_untouched(self):
        self.check('''
            core:set_enabled(true)
            core:submit({
                schema = 1,
                id = "seq",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 2 }, { mask = 0, frames = 1 } } }
            })

            for _ = 1, 3 do
                core:before_tick()
                core:after_tick()
            end

            assert(store.responses.seq.status == "completed" and #store.traces.seq.samples == 3)
            assert(game.inputs[1] == 16 and game.inputs[2] == 16 and game.inputs[3] == 0)
            assert(game.p1 == 128 and game.p2 == 0 and game.releases == 1)
            assert(store.traces.seq.samples[1].requested_mask == 16)
        ''')

    def test_default_disabled_unknown_online_and_context_change(self):
        self.check('''
            ---@type SF6Lab.Command
            local command = {
                schema = 1,
                id = "disabled",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 2 } } }
            }
            assert(core:submit(command).status == "failed" and #game.inputs == 0)

            core:set_enabled(true)
            game.offline = false
            command.id = "online"
            assert(core:submit(command).status == "failed" and #game.inputs == 0)

            game.offline = true
            command.id = "ok"
            core:submit(command)
            core:before_tick()
            core:after_tick()

            game.token = "different-battle"
            core:before_tick()
            assert(store.responses.ok.status == "failed" and store.responses.ok.result.reason == "context_lost")
            assert(game.p2 == 0 and game.releases == 1)
        ''')

    def test_idempotence_persisted_response_and_stale_startup(self):
        self.check('''
            core:set_enabled(true)
            ---@type SF6Lab.Command
            local command = {
                schema = 1,
                id = "import",
                op = "slots_import",
                args = { slot = 0, inputs = { 32, 0 } }
            }
            core:submit(command)
            core:submit(command)

            local restarted = Core.new(game, store)
            restarted:set_enabled(true)
            restarted:submit(command)
            assert(game.imported == 1)

            restarted:reject_stale({
                schema = 1,
                id = "stale",
                op = "slots_import",
                args = { slot = 0, inputs = { 64 } }
            })
            assert(store.responses.stale.status == "failed" and game.imported == 1)

            store.responses.inflight = {
                schema = 1,
                id = "inflight",
                status = "accepted"
            }
            command.id = "inflight"
            restarted:submit(command)
            assert(game.imported == 1)
        ''')

    def test_busy_status_and_stop_release(self):
        self.check('''
            core:set_enabled(true)
            core:submit({
                schema = 1,
                id = "a",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 20 } } }
            })
            core:before_tick()
            core:after_tick()

            assert(core:submit({
                schema = 1,
                id = "b",
                op = "observe",
                args = { frames = 1 }
            }).status == "failed")
            assert(core:submit({
                schema = 1,
                id = "s",
                op = "status",
                args = {}
            }).result.active.id == "a")

            core:submit({
                schema = 1,
                id = "stop",
                op = "stop",
                args = {}
            })
            assert(store.responses.a.result.reason == "interrupted" and game.p2 == 0)
        ''')

    def test_native_slot_capacity_backup_and_rollback(self):
        self.check('''
            core:set_enabled(true)
            game.slots[0].capacity = 1
            ---@type SF6Lab.Command
            local command = {
                schema = 1,
                id = "small",
                op = "slots_import",
                args = { slot = 0, inputs = { 32, 0 } }
            }
            assert(core:submit(command).status == "failed" and game.imported == 0)

            game.slots[0].capacity = 10
            command.id = "ok"
            core:submit(command)
            assert(store.backups.ok.slot.inputs[2] == 16 and game.slots[0].inputs[1] == 32)

            game.fail_import = true
            command.id = "partial"
            command.args.inputs = { 64 }
            assert(core:submit(command).status == "failed")
            assert(game.slots[0].inputs[1] == 32 and game.slots[0].inputs[2] == 0)
        ''')

    def test_native_playback_exclusive_and_restores_selection(self):
        self.check('''
            core:set_enabled(true)
            game.playing = true
            ---@type SF6Lab.Command
            local command = {
                schema = 1,
                id = "external",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 1 } } }
            }
            assert(core:submit(command).status == "failed")

            game.playing = false
            core:submit({
                schema = 1,
                id = "play",
                op = "play",
                args = { slot = 3, frames = 2 }
            })
            assert(game.slots[3].active and not game.slots[1].active)

            for _ = 1, 2 do
                core:before_tick()
                core:after_tick()
            end

            assert(not game.playing and game.slots[1].active and game.slots[3].weight == 4)
        ''')

    def test_limits_opposites_player_and_guard_enum(self):
        self.check('''
            core:set_enabled(true)
            for index, mask in ipairs({
                3,
                12,
                1024,
                -1
            }) do
                assert(core:submit({
                    schema = 1,
                    id = "bad" .. index,
                    op = "sequence",
                    args = { steps = { { mask = mask, frames = 1 } } }
                }).status == "failed")
            end

            assert(core:submit({
                schema = 1,
                id = "long",
                op = "observe",
                args = { frames = 3601 }
            }).status == "failed")
            assert(core:submit({
                schema = 1,
                id = "p1",
                op = "observe",
                args = { frames = 1, player = 1 }
            }).status == "failed")
            assert(core:submit({
                schema = 1,
                id = "guard_bad",
                op = "setting_guard",
                args = { value = 42 }
            }).status == "failed")
            assert(core:submit({
                schema = 1,
                id = "guard",
                op = "setting_guard",
                args = { value = 1 }
            }).result.after == 1)
        ''')

    def test_missing_input_callback_fails_and_disable_releases(self):
        self.check('''
            core:set_enabled(true)
            game.missing_callback = true
            core:submit({
                schema = 1,
                id = "missing",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 1 } } }
            })
            core:before_tick()
            core:after_tick()
            assert(store.responses.missing.status == "failed" and game.p2 == 0)

            game.missing_callback = false
            core:submit({
                schema = 1,
                id = "disable",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 3 } } }
            })
            core:before_tick()
            core:after_tick()
            core:set_enabled(false)
            assert(game.p2 == 0 and core.active == nil)
        ''')

    def test_no_game_effect_before_durable_receipt(self):
        self.check('''
            core:set_enabled(true)
            store.fail_writes = true
            pcall(core.submit, core, {
                schema = 1,
                id = "disk",
                op = "slots_import",
                args = { slot = 0, inputs = { 32 } }
            })
            assert(game.imported == 0)

            store.fail_writes = false
            core:submit({
                schema = 1,
                id = "disk",
                op = "slots_import",
                args = { slot = 0, inputs = { 32 } }
            })
            assert(game.imported == 0)
        ''')

    def test_trace_write_failure_is_terminal_and_releases_input(self):
        self.check('''
            core:set_enabled(true)
            store.write_trace = function()
                error("trace disk full")
            end

            core:submit({
                schema = 1,
                id = "trace",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 1 } } }
            })
            core:before_tick()
            core:after_tick()
            assert(store.responses.trace.status == "failed")
            assert(store.responses.trace.result.reason == "trace_write_failed" and game.p2 == 0)
        ''')

    def test_cleanup_failure_reports_failed_and_stop_can_retry(self):
        self.check('''
            core:set_enabled(true)
            local release_input = game.release_input
            game.release_input = function()
                error("transient release failure")
            end

            core:submit({
                schema = 1,
                id = "cleanup",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 1 } } }
            })
            core:before_tick()
            core:after_tick()
            assert(store.responses.cleanup.status == "failed" and game.p2 == 16)

            game.release_input = release_input
            core:submit({
                schema = 1,
                id = "retry_stop",
                op = "stop",
                args = {}
            })
            assert(game.p2 == 0 and store.responses.retry_stop.status == "completed")
        ''')

    def test_rejects_paused_mutation_and_sparse_extra_fields(self):
        self.check('''
            core:set_enabled(true)
            local get_context = game.context
            game.context = function(self)
                local context = get_context(self)
                context.paused = true
                return context
            end

            assert(core:submit({
                schema = 1,
                id = "pause",
                op = "play",
                args = { slot = 0, frames = 1 }
            }).status == "failed")
            assert(not game.playing)
            game.context = get_context

            local bad_steps = {
                { { mask = 0, frames = 1 }, extra = 1 },
                { [1] = { mask = 0, frames = 1 }, [3] = { mask = 0, frames = 1 } }
            }
            for index, steps in ipairs(bad_steps) do
                assert(core:submit({
                    schema = 1,
                    id = "sparse" .. index,
                    op = "sequence",
                    args = { steps = steps }
                }).status == "failed")
            end

            assert(core:submit({
                schema = 1,
                id = "unknown",
                op = "status",
                args = { extra = true }
            }).status == "failed")
        ''')

    def test_import_and_guard_readback_failures_restore(self):
        self.check('''
            core:set_enabled(true)
            local import_slot = game.import_slot
            game.import_slot = function(self, slot, inputs)
                import_slot(self, slot, inputs)
                self.slots[slot].num = 0
            end

            assert(core:submit({
                schema = 1,
                id = "readback",
                op = "slots_import",
                args = { slot = 0, inputs = { 64 } }
            }).status == "failed")
            assert(game.slots[0].inputs[2] == 16 and game.slots[0].num == 2)

            game.set_guard = function(self, value)
                if value ~= 1 then
                    self.guard = value
                end
            end

            assert(core:submit({
                schema = 1,
                id = "guard_readback",
                op = "setting_guard",
                args = { value = 1 }
            }).status == "failed")
            assert(game.guard == 0)
        ''')

    def test_sdk_context_fails_closed_and_character_change_changes_token(self):
        self.check('''
            local adapter, environment = require("sdk_fixture").new()
            local initial = adapter:context()
            assert(initial.offline_training and not initial.paused)

            adapter.character_ids[2] = 3
            assert(adapter:context().token ~= initial.token)

            environment.rule.fields.GameMode = 18
            assert(not adapter:context().offline_training)
            environment.rule.fields.GameMode = 2
            assert(not adapter:context().offline_training)
            environment.rule.fields.GameMode = 77
            assert(not adapter:context().offline_training)

            environment.rule.fields.GameMode = 1
            environment.pause.fields._CurrentPauseTypeBit = nil
            assert(adapter:context().paused)

            environment.network.fields["<Session>k__BackingField"] = nil
            assert(not adapter:context().offline_training)
        ''')

    def test_sdk_input_ownership_p1_untouched_and_new_writes_preserved(self):
        self.check('''
            local adapter, environment = require("sdk_fixture").new()
            adapter:set_input(16)
            adapter:inject_input(2)
            adapter:inject_input(2)
            assert(adapter:input_confirmed() and environment.p2.fields.pl_input_new == 16 and #environment.p1.writes == 0)

            adapter:release_input()
            assert(environment.p2.fields.pl_input_new == 0)

            adapter:set_input(32)
            adapter:inject_input(2)
            environment.p2.fields.pl_input_new = 64
            adapter:release_input()
            assert(environment.p2.fields.pl_input_new == 64 and environment.p2.fields.pl_sw_new == 0)

            adapter:set_input(16)
            adapter:inject_input(2)
            local writes = #environment.p2.writes
            environment.rule.fields.GameMode = 18
            adapter:release_input()
            assert(#environment.p2.writes == writes and adapter.inputs[2].pending_mask == nil and adapter.inputs[2].owned_input == nil)
        ''')

    def test_sdk_failed_release_remains_owned_for_retry(self):
        self.check('''
            local adapter, environment = require("sdk_fixture").new()
            adapter:set_input(16)
            adapter:inject_input(2)
            environment.p2.fail_field = "pl_sw_new"
            assert(not pcall(adapter.release_input, adapter) and adapter.inputs[2].owned_input ~= nil)

            environment.p2.fail_field = nil
            adapter:release_input()
            assert(environment.p2.fields.pl_input_new == 0 and environment.p2.fields.pl_sw_new == 0 and adapter.inputs[2].owned_input == nil)
        ''')

    def test_all_lua_sources_compile(self):
        for path in (ROOT / "mod").rglob("*.lua"):
            self.lua.execute('assert(load(...))', path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
