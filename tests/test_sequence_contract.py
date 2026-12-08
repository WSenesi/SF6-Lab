"""Verify control, direction semantics and action evidence offline, without a game."""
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


class SequenceProtocolTests(unittest.TestCase):
    def test_control_requires_boolean(self):
        for enabled in (True, False):
            validate_command(make_command("control", {"enabled": enabled}))
        for args in ({}, {"enabled": 1}, {"enabled": None}, {"enabled": "true"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                validate_command(make_command("control", args))

    def test_shared_steps_require_both_players_for_the_entire_sequence(self):
        shared = {"p1_mask": 0, "p2_mask": 16, "frames": 2}
        validate_command(make_command("sequence", {"steps": [shared]}))
        for step in ({"mask": 0, "frames": 1}, {"p1_mask": 0, "frames": 1},
                     {**shared, "p1_mask": 12}, {**shared, "mask": 0}):
            with self.subTest(step=step), self.assertRaises(ValueError):
                validate_command(make_command("sequence", {"steps": [shared, step]}))

    def test_direction_modes_and_explicit_action_identity(self):
        steps = [{"mask": 6 | 16, "frames": 1}]
        validate_command(make_command("sequence", {"steps": steps}))
        for mode in ("absolute", "relative_initial", "relative_current"):
            validate_command(make_command("sequence", {
                "steps": steps, "direction_mode": mode,
                "target_action": {"character_id": 2, "action_id": 100},
            }))
        for mode in (None, False, "relative", []):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                validate_command(make_command("sequence", {"steps": steps, "direction_mode": mode}))
        for target in (None, {}, {"action_id": 100}, {"character_id": 2, "action_id": True},
                       {"character_id": -1, "action_id": 100},
                       {"character_id": 2, "action_id": 100, "name": "guess"}):
            with self.subTest(target=target), self.assertRaises(ValueError):
                validate_command(make_command("sequence", {"steps": steps, "target_action": target}))


@unittest.skipIf(LuaRuntime is None, "lupa unavailable; install pinned offline test dependency")
class SequenceRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().test_package_path = ";".join((ROOT / p).as_posix() for p in (
            "mod/reframework/autorun/?.lua", "tests/lua/?.lua"))
        self.lua.execute('''
            package.path = test_package_path .. ";" .. package.path
            game, store = require("fake_game").new()
            core = require("sf6_lab.core").new(game, store)
            function command(id, op, args)
                return core:submit({ schema = 1, id = id, op = op, args = args })
            end

            function start_target(frames)
                core:set_enabled(true)
                return command("sequence", "sequence", {
                    steps = { { mask = 16, frames = frames } },
                    target_action = { character_id = 2, action_id = 100 },
                })
            end

            function tick(action_id, action_frame)
                core:before_tick()
                game.action_id = action_id
                game.action_frame_raw = action_frame
                core:after_tick()
            end
        ''')

    def test_control_enable_disable_and_cleanup_failure(self):
        self.lua.execute('''
            assert(command("enable", "control", { enabled = true }).result.enabled)
            assert(start_target(3).status == "running")
            tick(0, 1)
            game.offline = false
            local disabled = command("disable", "control", { enabled = false })
            assert(disabled.status == "completed" and not disabled.result.enabled)
            assert(game.p2 == 0 and core.active == nil)
            assert(store.responses.sequence.result.reason == "control_disabled")
            assert(command("enable_online", "control", { enabled = true }).status == "failed")

            game.release_input = function()
                error("release failed")
            end
            local failed = command("failed_disable", "control", { enabled = false })
            assert(failed.status == "failed" and #failed.result.cleanup_errors == 1)
            assert(not core.enabled)
        ''')

    def test_control_persisted_intent_and_observe_keeps_running(self):
        self.lua.execute('''
            store.fail_writes = true
            pcall(command, "enable", "control", { enabled = true })
            assert(not core.enabled)
            store.fail_writes = false
            command("observe", "observe", { frames = 2 })
            assert(command("disable", "control", { enabled = false }).status == "completed")
            assert(core.active.id == "observe")
            tick(0, 1)
            tick(0, 2)
            assert(store.responses.observe.status == "completed")
        ''')

    def test_target_transition_is_distinct_from_sequence_completion(self):
        self.lua.execute('''
            assert(start_target(3).status == "running")
            tick(0, 1)
            tick(100, 0)
            tick(100, 1)
            local trace = store.traces.sequence
            local result = store.responses.sequence.result.target_result
            assert(store.responses.sequence.status == "completed")
            assert(result.outcome == "triggered" and result.first_sample_index == 2)
            assert(result.observation_completed and result.action_samples_complete)
            assert(trace.initial_sample.p2.action_id == 0 and #trace.action_events == 1)
            assert(trace.action_events[1].kind == "action_changed")
            assert(trace.target_result.first_callback_tick == 2)
        ''')

    def test_preexisting_target_and_same_id_rollback_do_not_prove_trigger(self):
        self.lua.execute('''
            game.action_id = 100
            game.action_frame_raw = 10
            start_target(1)
            tick(100, 11)
            assert(store.responses.sequence.result.target_result.outcome == "not_observed")
            assert(#store.traces.sequence.action_events == 0)

            game, store = require("fake_game").new()
            core = require("sf6_lab.core").new(game, store)
            game.action_id = 100
            game.action_frame_raw = 10
            start_target(1)
            tick(100, 0)
            local result = store.responses.sequence.result.target_result
            assert(result.outcome == "inconclusive" and result.same_action_restart_candidate)
            assert(store.traces.sequence.action_events[1].kind == "same_action_frame_reset_candidate")
        ''')

    def test_other_action_missing_action_and_interruption(self):
        for mode, expected in (("other", "other_action"), ("missing", "inconclusive"),
                               ("stop", "inconclusive"), ("unchanged", "not_observed")):
            with self.subTest(mode=mode):
                self.setUp()
                self.lua.globals().test_mode = mode
                self.lua.globals().expected = expected
                self.lua.execute('''
                    start_target(test_mode == "stop" and 3 or 1)
                    if test_mode == "other" then
                        tick(200, 0)
                    elseif test_mode == "missing" then
                        tick(nil, 0)
                    else
                        tick(0, 1)
                    end

                    if test_mode == "stop" then
                        command("stop", "stop", {})
                    end

                    assert(store.responses.sequence.result.target_result.outcome == expected)
                ''')

    def test_missing_baseline_retains_error_and_cannot_invent_onset(self):
        self.lua.execute('''
            local sample = game.sample
            game.sample = function()
                error("baseline unavailable")
            end
            start_target(1)
            game.sample = sample
            tick(100, 0)
            local trace = store.traces.sequence
            assert(trace.initial_sample == nil and trace.initial_sample_error:find("baseline unavailable"))
            assert(trace.target_result.outcome == "inconclusive")
            assert(store.responses.sequence.status == "completed")
        ''')

    def test_cleanup_failure_does_not_rewrite_completed_observation(self):
        self.lua.execute('''
            start_target(1)
            game.release_input = function()
                error("release failed")
            end
            tick(0, 1)
            local response = store.responses.sequence
            assert(response.status == "failed")
            assert(response.result.target_result.observation_completed)
            assert(response.result.target_result.outcome == "not_observed")
        ''')

    def test_target_character_and_direction_validation(self):
        self.lua.execute('''
            core:set_enabled(true)
            game.character_ids[2] = 3
            assert(start_target(1).status == "failed" and #game.inputs == 0)
            assert(command("bad_direction", "sequence", {
                steps = { { mask = 4, frames = 1 } }, direction_mode = false,
            }).status == "failed")
            game.rl_dir = nil
            assert(command("missing_initial", "sequence", {
                steps = { { mask = 4, frames = 1 } }, direction_mode = "relative_initial",
            }).status == "failed")
            game.rl_dir = false
            local set_input = game.set_input
            game.set_input = function(self, mask, direction_mode, initial_facing)
                assert(direction_mode == "relative_initial" and initial_facing == false)
                set_input(self, mask)
            end
            command("initial", "sequence", {
                steps = { { mask = 4, frames = 1 } }, direction_mode = "relative_initial",
            })
            game.rl_dir = true
            tick(0, 1)
            assert(store.traces.initial.direction_mode == "relative_initial")
        ''')

    def test_shared_confirmation_and_release_preserve_newer_player_input(self):
        self.lua.execute('''
            local adapter, environment = require("sdk_fixture").new()
            adapter:set_input(4, "relative_initial", false, 4, true)
            adapter:inject_input(1)
            assert(not adapter:input_confirmed())
            adapter:inject_input(2)
            assert(adapter:input_confirmed())
            assert(environment.p1.fields.pl_input_new == 8 and environment.p2.fields.pl_input_new == 4)
            environment.p1.fields.pl_input_new = 16
            adapter:release_input()
            assert(environment.p1.fields.pl_input_new == 16 and environment.p2.fields.pl_input_new == 0)
            adapter:set_input(32, "absolute")
            assert(adapter.inputs[1].pending_mask == nil)
        ''')

    def test_adapter_direction_mapping_and_facing_policy(self):
        self.lua.execute('''
            local adapter, environment = require("sdk_fixture").new()
            local right = adapter:input_directions(6 | 16, true)
            local left = adapter:input_directions(6 | 16, false)
            -- Live pl_input_new uses left=4/right=8; the public sequence uses right=4/left=8.
            assert(right.absolute_direction == 1 and right.relative_direction == 1)
            assert(left.absolute_direction == 1 and left.relative_direction == 3)
            assert(left.absolute_mask == 10 | 16 and left.relative_mask == 6 | 16)
            assert(not left.facing_right)
            assert(adapter:input_directions(12, true).absolute_direction == nil)

            environment.p2.fields.rl_dir = false
            adapter:set_input(6 | 16, "absolute")
            adapter:inject_input(2)
            assert(environment.p2.fields.pl_input_new == 10 | 16)
            adapter:release_input()

            adapter:set_input(6 | 16, "relative_initial", false)
            environment.p2.fields.rl_dir = true
            adapter:inject_input(2)
            assert(environment.p2.fields.pl_input_new == 6 | 16)
            adapter:release_input()

            adapter:set_input(6 | 16, "relative_current")
            adapter:inject_input(2)
            assert(environment.p2.fields.pl_input_new == 10 | 16)
            environment.p2.fields.rl_dir = false
            adapter:inject_input(2)
            assert(environment.p2.fields.pl_input_new == 6 | 16)
            assert(adapter.inputs[2].applied_mask == 6 | 16 and adapter.inputs[2].applied == 2)
            local sample = adapter:sample()
            assert(sample.p2.input_directions.relative_direction == 3)
            assert(sample.applied_mask == 6 | 16)
            assert(#environment.p1.writes == 0)
            adapter:release_input()
            assert(adapter.inputs[2].applied == 0 and adapter.inputs[2].applied_mask == nil)
            assert(adapter:sample().applied_input_callbacks == 0)
            assert(not adapter:input_confirmed())

            environment.p2.fields.rl_dir = nil
            adapter:set_input(4, "relative_current")
            local writes = #environment.p2.writes
            assert(not pcall(adapter.inject_input, adapter, 2))
            assert(#environment.p2.writes == writes)
            assert(adapter:sample().diagnostics["p2.input_directions"] ~= nil)
        ''')

    def test_control_types_are_optional_context_evidence(self):
        self.lua.execute('''
            local adapter, environment = require("sdk_fixture").new()
            local context = adapter:context()
            assert(context.control_types[1] == 0 and context.control_types[2] == 1)
            local players = environment.tm.fields._tData.fields.SelectMenu.fields.PlayerDatas
            players[1].fields.InputType = nil
            context = adapter:context()
            assert(context.offline_training and context.control_types == nil)
        ''')


if __name__ == "__main__":
    unittest.main()
