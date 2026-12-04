"""Native setup orchestration uses fake requests and SDK-free on_frame callbacks."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / ".deps/python"))
from sf6lab.protocol import make_command, validate_command

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


class SetupProtocolTests(unittest.TestCase):
    def test_setup_accepts_only_explicit_p2_configuration(self):
        for args in ({"character_id": 2}, {"control_type": 0}, {"control_type": 1},
                     {"character_id": 2, "control_type": 1, "color_id": 0, "costume_id": 0}):
            validate_command(make_command("setup", args))
        for args in ({}, {"player": 2}, {"character_id": True}, {"control_type": 2},
                     {"character_id": -1}, {"color_id": None}, {"costume_id": 0.5}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                validate_command(make_command("setup", args))


@unittest.skipIf(LuaRuntime is None, "lupa unavailable; install pinned offline test dependency")
class SetupRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().source_root = ROOT.as_posix()
        self.lua.execute('''
            package.path = source_root .. "/mod/reframework/autorun/?.lua;"
                .. source_root .. "/tests/lua/?.lua;" .. package.path
            Core = require("sf6_lab.core")
            game, store = require("fake_game").new()
            core = Core.new(game, store)
            core:set_enabled(true)
            setup_command = {
                schema = 1,
                id = "setup",
                op = "setup",
                args = { character_id = 3, control_type = 0 },
            }
            function ready()
                game.setup_check = {
                    ready = true,
                    matched = true,
                    p1_preserved = true,
                    snapshot = { phase = "ready", character_id = 3, control_type = 0 },
                }
            end
        ''')

    def test_transition_survives_context_change_and_requires_ready_ticks(self):
        self.lua.execute('''
            assert(core:submit(setup_command).status == "running")
            assert(game.setup_applies == 0 and core.active == nil)
            game.offline = false
            game.token = "transition"
            for _ = 1, 3 do
                core:poll_setup()
                core:before_tick()
                core:after_tick()
            end
            assert(core.pending_setup ~= nil)
            assert(core:status().setup.poll_count == 3)
            game.offline = true
            game.token = "new-training"
            ready()
            core:poll_setup()
            core:poll_setup()
            assert(store.responses.setup.status == "running")
            core:before_tick()
            core:poll_setup()
            assert(store.responses.setup.status == "completed")
            assert(store.responses.setup.result.last_snapshot.phase == "ready")
            assert(core.pending_setup == nil and game.setup_applies == 1)
        ''')

    def test_ready_streak_resets_when_transition_returns(self):
        self.lua.execute('''
            core:submit(setup_command)
            ready()
            core:poll_setup()
            game.setup_check.ready = false
            core:before_tick()
            core:poll_setup()
            ready()
            core:poll_setup()
            assert(store.responses.setup.status == "running")
            core:before_tick()
            core:poll_setup()
            assert(store.responses.setup.status == "completed")
        ''')

    def test_existing_sequence_is_released_before_native_request(self):
        self.lua.execute('''
            core:submit({ schema = 1, id = "sequence", op = "sequence", args = {
                steps = { { mask = 16, frames = 10 } },
            } })
            core:before_tick()
            core:after_tick()
            assert(game.p2 == 16)
            local apply_setup = game.apply_setup
            game.apply_setup = function(self, plan)
                assert(self.p2 == 0 and core.active == nil)
                assert(store.responses.setup.status == "running")
                apply_setup(self, plan)
            end
            core:submit(setup_command)
            assert(store.responses.sequence.result.reason == "setup_requested")
            core:poll_setup()
            assert(game.setup_applies == 1)
        ''')

    def test_failed_cleanup_or_receipt_prevents_native_request(self):
        for failure in ("cleanup", "receipt"):
            with self.subTest(failure=failure):
                self.setUp()
                self.lua.globals().test_failure = failure
                self.lua.execute('''
                    if test_failure == "cleanup" then
                        game.release_input = function()
                            error("release unavailable")
                        end
                    else
                        store.fail_writes = true
                    end
                    core:submit(setup_command)
                    assert(game.setup_applies == 0 and core.pending_setup == nil)
                ''')

    def test_failed_capture_finalization_prevents_setup(self):
        self.lua.execute('''
            core:submit({ schema = 1, id = "sequence", op = "sequence", args = {
                steps = { { mask = 16, frames = 10 } },
            } })
            store.write_trace = function()
                error("trace write failed")
            end
            assert(core:submit(setup_command).status == "failed")
            assert(game.setup_applies == 0 and core.pending_setup == nil)
        ''')

    def test_disabled_not_ready_and_invalid_arguments_do_not_mutate(self):
        self.lua.execute('''
            core:set_enabled(false)
            assert(core:submit(setup_command).status == "failed")
            core:set_enabled(true)
            setup_command.id = "not_ready"
            game.prepare_setup = function()
                error("native setup not ready")
            end
            assert(core:submit(setup_command).status == "failed")
            for index, args in ipairs({ {}, { player = 2 }, { control_type = 2 }, { color_id = false } }) do
                setup_command.id = "invalid" .. index
                setup_command.args = args
                assert(core:submit(setup_command).status == "failed")
            end
            assert(game.setup_applies == 0)
        ''')

    def test_pending_setup_blocks_other_experiments_and_duplicate_apply(self):
        self.lua.execute('''
            core:submit(setup_command)
            core:submit(setup_command)
            core:poll_setup()
            assert(game.setup_applies == 1)
            assert(core:submit({ schema = 1, id = "capture", op = "observe",
                args = { frames = 1 } }).status == "failed")
            setup_command.id = "second"
            assert(core:submit(setup_command).status == "failed")
            assert(game.setup_applies == 1)
        ''')

    def test_apply_failure_is_unknown_with_plan_and_never_retried(self):
        self.lua.execute('''
            local apply_setup = game.apply_setup
            game.apply_setup = function(self, plan)
                apply_setup(self, plan)
                error("native call may have started")
            end
            assert(core:submit(setup_command).status == "running")
            core:poll_setup()
            local response = store.responses.setup
            assert(response.status == "unknown" and core.pending_setup == nil)
            assert(response.result.before.character_ids[1] == 1)
            assert(response.result.desired.character_id == 3)
            assert(response.result.last_snapshot.character_ids[1] == 1)
            assert(response.result.native_request_attempted and not response.result.native_request_cancellable)
            core:submit(setup_command)
            assert(game.setup_applies == 1)
        ''')

    def test_stop_and_disable_only_stop_wait_with_unknown_result(self):
        for operation in ("stop", "control"):
            with self.subTest(operation=operation):
                self.setUp()
                self.lua.globals().test_operation = operation
                self.lua.execute('''
                    core:submit(setup_command)
                    core:poll_setup()
                    local response = core:submit({ schema = 1, id = "stop", op = test_operation,
                        args = test_operation == "control" and { enabled = false } or {} })
                    assert(response.status == "completed")
                    assert(store.responses.setup.status == "unknown" and core.pending_setup == nil)
                    local result = store.responses.setup.result
                    assert(result.before.character_ids[1] == 1 and result.desired.character_id == 3)
                    assert(result.last_snapshot.phase == "transition")
                    assert(store.responses.setup.error:find("does not cancel"))
                    assert(game.setup_applies == 1)
                ''')

    def test_stopped_or_timed_out_setup_cannot_reenable_input_during_transition(self):
        for termination in ("stop", "timeout"):
            with self.subTest(termination=termination):
                self.setUp()
                self.lua.globals().termination = termination
                self.lua.execute('''
                    core:submit(setup_command)
                    local adapter, environment = require("sdk_fixture").new()
                    local work = environment.flow.fields.m_flow_work
                    work.fields.IsTransitioning = true
                    work.fields._FlowMap.fields.IsReloadAsset = true
                    game.context = function()
                        return adapter:context()
                    end

                    if termination == "stop" then
                        core:submit({ schema = 1, id = "stop", op = "stop", args = {} })
                    else
                        for _ = 1, 1800 do
                            core:poll_setup()
                        end
                    end

                    assert(store.responses.setup.status == "unknown" and core.pending_setup == nil)
                    local enabled = core:submit({ schema = 1, id = "enable", op = "control",
                        args = { enabled = true } })
                    assert(enabled.status == "failed" and not core.enabled)
                    core:set_enabled(true)
                    local sequence = core:submit({ schema = 1, id = "sequence", op = "sequence",
                        args = { steps = { { mask = 16, frames = 1 } } } })
                    assert(sequence.status == "failed" and #game.inputs == 0)
                ''')

    def test_timeout_and_p1_mismatch_preserve_last_evidence(self):
        self.lua.execute('''
            core:submit(setup_command)
            for _ = 1, 1799 do
                core:poll_setup()
            end
            assert(store.responses.setup.status == "running")
            core:poll_setup()
            assert(store.responses.setup.status == "unknown")
            assert(store.responses.setup.result.reason == "setup_timeout")
            assert(store.responses.setup.result.poll_count == 1800)
            assert(not core.enabled)
            core:set_enabled(true)
            setup_command.id = "p1_mismatch"
            core:submit(setup_command)
            ready()
            game.setup_check.p1_preserved = false
            core:poll_setup()
            assert(store.responses.p1_mismatch.status == "unknown")
            assert(store.responses.p1_mismatch.result.reason == "p1_changed")
        ''')

    def test_restart_preserves_plan_and_does_not_replay_request(self):
        self.lua.execute('''
            core:submit(setup_command)
            core:poll_setup()
            local restarted = Core.new(game, store)
            restarted:recover_startup(setup_command)
            local response = store.responses.setup
            assert(response.status == "unknown")
            assert(response.result.before.character_ids[1] == 1 and response.result.desired.character_id == 3)
            assert(game.setup_applies == 1)
        ''')

    def test_read_error_and_disable_cleanup_error_preserve_unknown_outcome(self):
        self.lua.execute('''
            core:submit(setup_command)
            core:poll_setup()
            game.check_setup = function()
                error("unexpected read failure")
            end
            core:poll_setup()
            assert(store.responses.setup.status == "unknown")
            assert(store.responses.setup.result.reason == "setup_read_failed")
            assert(store.responses.setup.result.last_snapshot.phase == "transition")

            core:set_enabled(true)
            setup_command.id = "disable_failure"
            core:submit(setup_command)
            game.release_input = function()
                error("cleanup failed")
            end
            local disabled = core:submit({ schema = 1, id = "disable", op = "control", args = { enabled = false } })
            assert(disabled.status == "failed" and not core.enabled)
            assert(store.responses.disable_failure.status == "unknown")
            assert(#store.responses.disable_failure.result.cleanup_errors == 1)
        ''')

    def test_recovered_accepted_receipt_does_not_claim_call_was_not_attempted(self):
        self.lua.execute('''
            store.responses.setup = {
                schema = 1,
                id = "setup",
                status = "accepted",
                result = {
                    before = { character_id = 2 },
                    desired = { character_id = 3 },
                    last_snapshot = { character_id = 2 },
                    native_request_attempted = false,
                    native_request_cancellable = false,
                },
            }
            core:recover_startup(setup_command)
            local response = store.responses.setup
            assert(response.status == "unknown" and response.result.native_request_attempted == nil)
            assert(response.result.last_snapshot.character_id == 2 and game.setup_applies == 0)
        ''')

    def test_entry_polls_setup_without_battle_callbacks(self):
        self.lua.execute('''
            local entry_runtime
            game.install_hooks = function(_, runtime)
                entry_runtime = runtime
            end
            store.read_command = function()
                return nil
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
                on_pre_application_entry = function(name, callback)
                    assert(name == "UpdateBehavior")
                    update_callback = callback
                end,
                on_frame = function(callback)
                    frame_callback = callback
                end,
                on_draw_ui = function()
                end,
                on_script_reset = function()
                end,
            }
            log = {
                error = function(message)
                    error(message)
                end,
            }
            assert(loadfile(source_root .. "/mod/reframework/autorun/sf6_lab.lua"))()
            entry_runtime:set_enabled(true)
            entry_runtime:submit(setup_command)
            frame_callback()
            assert(entry_runtime.pending_setup.poll_count == 0 and game.setup_applies == 0)
            update_callback()
            assert(entry_runtime.pending_setup.poll_count == 1)
            assert(entry_runtime.ticks == 0 and game.setup_applies == 1)
        ''')


if __name__ == "__main__":
    unittest.main()
