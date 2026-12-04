"""Run entry request orchestration against an SDK-free navigation adapter."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".deps/python"))

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


@unittest.skipIf(LuaRuntime is None, "lupa unavailable; install pinned offline test dependency")
class EntryRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().source_root = ROOT.as_posix()
        self.lua.execute('''
            package.path = source_root .. "/mod/reframework/autorun/?.lua;"
                .. source_root .. "/tests/lua/?.lua;" .. package.path
            Core = require("sf6_lab.core")
            game, store = require("fake_game").new()
            game.offline = false
            game.entry_begins = 0
            game.entry_polls = 0
            game.entry_cancels = 0
            game.entry_update = {
                status = "running",
                result = { stage = "title", events = { { operation = "observed" } } },
            }
            function game:flow_status()
                return { stage = "title" }
            end
            function game:flow_probe()
                return { stage = "title", type_names = { "mock.Title" } }
            end
            function game:begin_entry()
                assert(store.responses.entry.status == "accepted")
                self.entry_begins = self.entry_begins + 1
                return { cancelled = false }
            end
            function game:poll_entry(state)
                assert(not state.cancelled)
                self.entry_polls = self.entry_polls + 1
                return self.entry_update
            end
            function game:cancel_entry(state)
                self.entry_cancels = self.entry_cancels + 1
                state.cancelled = true
            end
            core = Core.new(game, store)
            entry_command = { schema = 1, id = "entry", op = "enter_training", args = {} }
            function request(identifier, operation, arguments)
                return core:submit({ schema = 1, id = identifier, op = operation, args = arguments or {} })
            end
        ''')

    def test_entry_starts_disabled_outside_training_and_stops_when_complete(self):
        self.lua.execute('''
            assert(core:submit(entry_command).status == "running")
            assert(not core.enabled and game.entry_begins == 1 and game.entry_polls == 0)
            core:poll_entry()
            assert(store.responses.entry.result.stage == "title")
            assert(core:status().entry.poll_count == 1)
            game.entry_update = { status = "completed", result = { stage = "training_ready" } }
            core:poll_entry()
            assert(core.pending_entry ~= nil)
            core:before_tick()
            core:poll_entry()
            core:poll_entry()
            assert(core.pending_entry == nil and game.entry_polls == 3)
            assert(store.responses.entry.status == "completed")
            assert(store.responses.entry.result.stage == "training_ready")
            assert(store.responses.entry.result.poll_count == 3)
            assert(game.entry_cancels == 1 and not core.enabled)
        ''')

    def test_flow_inspection_is_read_only_and_available_during_entry(self):
        self.lua.execute('''
            core:submit(entry_command)
            assert(request("flow", "flow_status").result.stage == "title")
            assert(request("probe", "flow_probe").result.type_names[1] == "mock.Title")
            assert(game.entry_polls == 0 and game.entry_begins == 1)
            assert(request("extra", "flow_status", { arbitrary = true }).status == "failed")
            assert(request("extra_entry", "enter_training", { target = "online" }).status == "failed")
        ''')

    def test_completed_observation_needs_consecutive_ready_state_and_advancing_battle(self):
        self.lua.execute('''
            core:submit(entry_command)
            game.entry_update = { status = "completed", result = { stage = "training_ready" } }
            core:poll_entry()
            core:poll_entry()
            assert(core.pending_entry ~= nil)
            core:before_tick()
            game.entry_update.status = "running"
            core:poll_entry()
            game.entry_update.status = "completed"
            core:poll_entry()
            assert(core.pending_entry ~= nil)
            core:before_tick()
            core:poll_entry()
            assert(store.responses.entry.status == "completed")
        ''')

    def test_busy_entry_does_not_enable_or_start_battle_mutation(self):
        self.lua.execute('''
            core:submit(entry_command)
            core:submit(entry_command)
            game.offline = true
            assert(request("second", "enter_training").status == "failed")
            assert(request("enable", "control", { enabled = true }).status == "failed")
            assert(request("capture", "observe", { frames = 1 }).status == "failed")
            assert(request("setup", "setup", { control_type = 0 }).status == "failed")
            assert(not pcall(core.set_enabled, core, true))
            assert(not core.enabled and game.entry_begins == 1 and game.setup_applies == 0)
        ''')

    def test_capture_and_setup_block_entry(self):
        for operation in ("observe", "setup"):
            with self.subTest(operation=operation):
                self.setUp()
                self.lua.globals().operation = operation
                self.lua.execute('''
                    game.offline = true
                    core:set_enabled(true)
                    local args = operation == "setup" and { control_type = 0 } or { frames = 5 }
                    assert(request("existing", operation, args).status == "running")
                    assert(core:submit(entry_command).status == "failed")
                    assert(game.entry_begins == 0)
                ''')

    def test_failed_accepted_receipt_prevents_navigation(self):
        self.lua.execute('''
            store.fail_writes = true
            core:submit(entry_command)
            core:poll_entry()
            assert(core.pending_entry == nil and game.entry_begins == 0 and game.entry_polls == 0)
        ''')

    def test_begin_exception_is_unknown_and_never_replayed(self):
        self.lua.execute('''
            function game:begin_entry()
                self.entry_begins = self.entry_begins + 1
                error("initialization unavailable")
            end
            assert(core:submit(entry_command).status == "unknown")
            core:submit(entry_command)
            assert(game.entry_begins == 1 and core.pending_entry == nil)
            assert(store.responses.entry.result.reason == "entry_begin_failed")
        ''')

    def test_stop_disable_and_shutdown_cancel_navigation_with_unknown_outcome(self):
        for action in ("stop", "disable", "shutdown"):
            with self.subTest(action=action):
                self.setUp()
                self.lua.globals().action = action
                self.lua.execute('''
                    core:submit(entry_command)
                    core:poll_entry()
                    if action == "stop" then
                        assert(request("stop", "stop").status == "completed")
                    elseif action == "disable" then
                        assert(request("disable", "control", { enabled = false }).status == "completed")
                    else
                        core:stop("script_reset")
                    end
                    core:poll_entry()
                    assert(game.entry_cancels == 1 and game.entry_polls == 1)
                    assert(core.pending_entry == nil and not core.enabled)
                    assert(store.responses.entry.status == "unknown")
                    assert(store.responses.entry.result.events[1].operation == "observed")
                    assert(store.responses.entry.error:find("not undone"))
                ''')

    def test_poll_exception_keeps_last_snapshot_and_cancels_future_navigation(self):
        self.lua.execute('''
            core:submit(entry_command)
            core:poll_entry()
            function game:poll_entry()
                error("native request threw")
            end
            core:poll_entry()
            assert(store.responses.entry.status == "unknown")
            assert(store.responses.entry.result.stage == "title")
            assert(store.responses.entry.result.reason == "entry_poll_failed")
            assert(game.entry_cancels == 1)
        ''')

    def test_adapter_failure_preserves_reason_and_does_not_retry(self):
        self.lua.execute('''
            core:submit(entry_command)
            game.entry_update = {
                status = "failed",
                result = { stage = "unrecognized_flow", reason = "unsupported_flow" },
                error = "flow has no known route",
            }
            core:poll_entry()
            core:poll_entry()
            assert(store.responses.entry.status == "failed")
            assert(store.responses.entry.result.reason == "unsupported_flow")
            assert(game.entry_polls == 1 and game.entry_cancels == 1)
        ''')

    def test_first_title_action_exception_preserves_current_poll_evidence_without_retry(self):
        self.lua.execute('''
            function game:poll_entry(state)
                self.entry_polls = self.entry_polls + 1
                state.last_result = {
                    stage = "title",
                    last_snapshot = { ui_state = "app.menu.UIFlowTitle.FlowMain.Wait" },
                    events = {
                        { action = "title.EventDecide", skip_pad_check = false },
                    },
                }
                error("title native action threw")
            end

            core:submit(entry_command)
            local navigation_state = core.pending_entry.state
            core:poll_entry()
            local response = store.responses.entry
            assert(response.status == "unknown")
            assert(response.result.reason == "entry_poll_failed")
            assert(response.result.stage == "title")
            assert(response.result.last_snapshot.ui_state == "app.menu.UIFlowTitle.FlowMain.Wait")
            assert(response.result.events[1].action == "title.EventDecide")
            assert(response.result.events[1].skip_pad_check == false)
            assert(response.error:find("title native action threw"))

            navigation_state.last_result.events[1].action = "changed_after_failure"
            core:poll_entry()
            core:submit(entry_command)
            assert(response.result.events[1].action == "title.EventDecide")
            assert(game.entry_polls == 1 and game.entry_begins == 1 and game.entry_cancels == 1)
            assert(core.pending_entry == nil and not core.enabled)
        ''')

    def test_callback_limit_bounds_navigation_without_battle_ticks(self):
        self.lua.execute('''
            core:submit(entry_command)
            core.pending_entry.poll_count = 17999
            core:poll_entry()
            assert(store.responses.entry.status == "unknown")
            assert(store.responses.entry.result.reason == "entry_poll_limit")
            assert(core.ticks == 0 and game.entry_cancels == 1)
        ''')

    def test_restart_retains_evidence_and_never_starts_navigation(self):
        self.lua.execute('''
            core:submit(entry_command)
            core:poll_entry()
            local restarted = Core.new(game, store)
            restarted:recover_startup(entry_command)
            assert(store.responses.entry.status == "unknown")
            assert(store.responses.entry.result.stage == "title")
            assert(store.responses.entry.result.reason == "interrupted_prior_generation")
            assert(game.entry_begins == 1 and restarted.pending_entry == nil)
        ''')

    def test_cancellation_error_is_reported_by_stop(self):
        self.lua.execute('''
            core:submit(entry_command)
            function game:cancel_entry()
                error("release navigation failed")
            end
            assert(request("stop", "stop").status == "failed")
            assert(store.responses.entry.status == "unknown")
            assert(store.responses.entry.result.cleanup_errors[1]:find("cancel_entry"))
            assert(core.pending_entry == nil)
        ''')

    def test_entry_point_polls_only_during_update_behavior(self):
        self.lua.execute('''
            game.install_hooks = function()
            end
            store.read_command = function()
                return nil
            end
            package.loaded["sf6_lab.game"] = { new = function() return game end }
            package.loaded["sf6_lab.storage"] = { new = function() return store end }
            local original_new = Core.new
            Core.new = function(...)
                core = original_new(...)
                return core
            end
            re = {
                on_frame = function(callback)
                    frame_callback = callback
                end,
                on_pre_application_entry = function(name, callback)
                    assert(name == "UpdateBehavior")
                    update_callback = callback
                end,
                on_draw_ui = function()
                end,
                on_script_reset = function(callback)
                    reset_callback = callback
                end,
            }
            log = { error = function(message) error(message) end }
            assert(loadfile(source_root .. "/mod/reframework/autorun/sf6_lab.lua"))()
            core:submit(entry_command)
            frame_callback()
            assert(game.entry_polls == 0)
            update_callback()
            assert(game.entry_polls == 1 and core.ticks == 0)
            reset_callback()
            update_callback()
            assert(game.entry_polls == 1 and game.entry_cancels == 1)
        ''')


if __name__ == "__main__":
    unittest.main()
