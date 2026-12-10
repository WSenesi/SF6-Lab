"""Exercise adapter measurements and native state ownership with SDK doubles."""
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
class LuaAdapterTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        paths = [ROOT / "mod/reframework/autorun/?.lua", ROOT / "tests/lua/?.lua"]
        self.lua.globals().test_package_path = ";".join(path.as_posix() for path in paths)
        self.lua.execute('''
            package.path = test_package_path .. ";" .. package.path
            adapter, environment = require("sdk_fixture").new()
            local _, fake_store = require("fake_game").new()
            store = fake_store
            runtime = require("sf6_lab.core").new(adapter, store)
            adapter.hooks.battle_hook = true
        ''')

    def prepare_complete_players(self):
        self.lua.execute('''
            for _, player in ipairs({ environment.p1, environment.p2 }) do
                for _, field_name in ipairs({
                    "pl_input_new",
                    "pl_sw_new",
                    "vital_new",
                    "focus_new",
                    "hit_stop",
                    "damage_time",
                    "guard_time",
                    "act_st",
                }) do
                    player.fields[field_name] = 0
                end

                player.fields.rl_dir = false
                player.pos = { x = { v = 0 }, y = { v = 0 } }
                player.mpActParam = {
                    ActionPart = {
                        _Engine = {
                            call = function(_, method)
                                if method == "get_ActionID" then
                                    return 0
                                end

                                if method == "get_ActionFrame" then
                                    return { v = 0 }
                                end

                                error("unexpected action method " .. method)
                            end,
                        },
                    },
                }
            end

            adapter.record_state = function()
                return 0
            end
        ''')

    def prepare_native_slots(self):
        self.lua.execute('''
            native_write_count = 0
            native_slots = {}
            local function object(fields)
                return {
                    fields = fields,
                    get_field = function(self, key)
                        return self.fields[key]
                    end,
                    set_field = function(self, key, value)
                        native_write_count = native_write_count + 1
                        self.fields[key] = value
                    end,
                }
            end

            for slot_index = 0, 7 do
                local input_buffer = {
                    call = function(_, method)
                        if method == "get_Length" then
                            return 1
                        end

                        if method == "GetValue" then
                            return 16
                        end

                        error("unexpected input buffer method " .. method)
                    end,
                }
                native_slots[slot_index] = object({
                    Frame = 1,
                    IsValid = true,
                    IsActive = true,
                    Weight = slot_index + 1,
                    InputData = object({ Num = 1, buff = input_buffer }),
                })
            end

            local collection = {
                call = function(_, _, slot_index)
                    return native_slots[slot_index]
                end,
            }
            native_record = {
                calls = {},
                playing = false,
                get_address = function()
                    return 901
                end,
                call = function(self, method, value)
                    self.calls[#self.calls + 1] = method
                    if method == "SetPlay" then
                        self.playing = value
                    end
                end,
            }
            adapter.slots = function()
                return collection
            end
            adapter.record = function()
                return native_record
            end
        ''')

    def test_native_boolean_representations_round_trip(self):
        self.prepare_native_slots()
        self.lua.execute('''
            for _, case in ipairs({
                { value = true, expected = true },
                { value = false, expected = false },
                { value = 1, expected = true },
                { value = 0, expected = false },
            }) do
                native_slots[1].fields.IsActive = case.value
                native_slots[1].fields.IsValid = case.value
                local exported = adapter:export_slot(1)
                assert(exported.active == case.expected and exported.valid == case.expected)

                local saved = adapter:start_playback(0)
                assert(saved.slots[2].active == case.expected and native_record.playing)
                adapter:stop_playback()
                assert(native_slots[1].fields.IsActive == case.expected)
                assert(native_slots[1].fields.Weight == 2)
                assert(not native_record.playing and adapter.playback == nil)
            end
        ''')

    def test_unknown_native_boolean_refuses_before_any_mutation(self):
        self.prepare_native_slots()
        self.lua.execute('''
            for _, case in ipairs({
                {},
                { value = 2 },
                { value = "false" },
                { value = {} },
            }) do
                native_slots[7].fields.IsActive = case.value
                local started, message = pcall(adapter.start_playback, adapter, 0)
                assert(not started and message:find("IsActive", 1, true))
                assert(native_write_count == 0 and #native_record.calls == 0)
                assert(adapter.playback == nil)

                local exported = pcall(adapter.export_slot, adapter, 7)
                assert(not exported)
                native_slots[7].fields.IsActive = true
                native_slots[7].fields.IsValid = case.value
                local valid, valid_error = pcall(adapter.export_slot, adapter, 7)
                assert(not valid and valid_error:find("IsValid", 1, true))
                native_slots[7].fields.IsValid = true
                assert(native_write_count == 0)
            end
        ''')

    def test_complete_sample_preserves_zero_and_false_values(self):
        self.prepare_complete_players()
        self.lua.execute('''
            local sample = adapter:sample()
            assert(sample.data_quality == "complete" and next(sample.diagnostics) == nil)
            assert(sample.p1.super_gauge_raw == 123 and sample.p2.super_gauge_raw == 456)
            assert(sample.projectiles == nil and sample.p1.boxes == nil)
            assert(sample.p1.vital_new == 0 and sample.p2.rl_dir == false)
            assert(sample.p1.action_frame_raw == 0 and sample.native_record_state == 0)
        ''')

    def test_partial_sample_records_nil_and_exception_with_first_trace_error(self):
        self.prepare_complete_players()
        self.lua.execute('''
            environment.p1.fields.vital_new = nil
            local read_field = environment.p2.get_field
            local focus_error = "first focus read failure"
            environment.p2.get_field = function(self, key)
                if key == "focus_new" then
                    error(focus_error, 0)
                end

                return read_field(self, key)
            end

            runtime:submit({
                schema = 1,
                id = "partial",
                op = "observe",
                args = { frames = 2 },
            })
            runtime:before_tick()
            runtime:after_tick()
            assert(runtime.active and runtime.active.samples[1].data_quality == "partial")
            assert(runtime.active.samples[1].diagnostics["p1.vital_new"] == "unavailable")
            assert(runtime.active.samples[1].diagnostics["p2.focus_new"] == focus_error)
            assert(runtime.active.samples[1].p1.vital_new == nil)

            focus_error = "second focus read failure"
            runtime:before_tick()
            runtime:after_tick()
            local response = store.responses.partial
            local trace = store.traces.partial
            assert(response.status == "completed" and response.result.data_quality == "partial")
            assert(trace.samples[2].diagnostics["p2.focus_new"] == focus_error)
            assert(trace.diagnostics["p2.focus_new"] == "first focus read failure")
            assert(response.result.diagnostics["p2.focus_new"] == "first focus read failure")
        ''')

    def test_one_unavailable_player_fails_capture_with_diagnostics(self):
        self.prepare_complete_players()
        self.lua.execute('''
            environment.p2.get_field = function()
                error("player field unreadable", 0)
            end
            environment.p2.pos = nil
            environment.p2.mpActParam = nil

            runtime:submit({
                schema = 1,
                id = "unavailable",
                op = "observe",
                args = { frames = 1 },
            })
            runtime:before_tick()
            runtime:after_tick()
            local response = store.responses.unavailable
            local trace = store.traces.unavailable
            assert(response.status == "failed" and response.result.reason == "sample_unavailable")
            assert(response.result.data_quality == "unavailable" and response.result.sample_count == 1)
            assert(trace.samples[1].p2.super_gauge_raw == 456 and trace.samples[1].p2.action_id == nil)
            assert(trace.diagnostics["p2.pl_input_new"] == "player field unreadable")
        ''')

    def test_box_capture_tracks_owners_and_slot_reuse(self):
        self.prepare_complete_players()
        self.lua.execute('''
            local size = { v = 12 }
            local rect = {
                HitPos = 0, TypeFlag = 1, OffsetX = size, OffsetY = size, SizeX = size, SizeY = size,
                get_field = function(self, name) return self[name] end,
            }
            local collision = { Infos = { _size = 1, _items = { [0] = rect } } }
            environment.p1.mpActParam.Collision = collision
            environment.p2.mpActParam.Collision = collision
            local work = {}
            local battle = sdk.find_type_definition("gBattle")
            local get_field = battle.get_field
            battle.get_field = function(self, name)
                if name == "Work" then
                    return { get_data = function() return { Global_work = work } end }
                end
                return get_field(self, name)
            end

            local tracks = { next_id = 1, slots = {} }
            for side = 0, 1 do
                work[side] = {
                    pl_no = side, owner_add = 1, pos = { x = size, y = size },
                    mpActParam = { Collision = collision },
                    get_address = function() return side + 100 end,
                    get_IsTeam1P = function() return side == 0 end,
                    get_IsR0Die = function() return false end,
                }
            end
            local first = adapter:sample(tracks)
            assert(first.p1.boxes.items[1].kind == "attack" and first.projectiles.count == 2)
            local ids = {}
            for _, item in ipairs(first.projectiles.items) do
                ids[item.owner] = item.track_id
                assert(item.boxes.items[1].size_x_raw == 12)
            end
            assert(ids.p1 ~= ids.p2)
            local shot = work[0]
            work[0] = nil
            local second = adapter:sample(tracks).projectiles
            assert(second.count == 1 and second.items[1].track_id == ids.p2)
            work[0] = shot
            adapter:sample(tracks)
            assert(tracks.slots[0].id ~= ids.p1 and tracks.slots[1].id == ids.p2)
        ''')

    def test_native_record_read_failure_marks_sample_partial(self):
        self.prepare_complete_players()
        self.lua.execute('''
            adapter.record_state = function()
                error("record object unavailable", 0)
            end
            local sample = adapter:sample()
            assert(sample.data_quality == "partial")
            assert(sample.native_record_state == nil)
            assert(sample.diagnostics.native_record_state == "record object unavailable")
        ''')

    def test_offline_training_uses_flow_map_when_network_mode_is_none(self):
        self.lua.execute('''
            environment.rule.fields.GameMode = 0
            local context = adapter:context()
            assert(context.offline_training and context.mode_name == "NONE")
            assert(context.flow_map_type == "app.battle.TrainingFlowMap")

            local work = environment.flow.fields.m_flow_work
            local flow_map = work.fields._FlowMap
            flow_map.get_type_definition = function()
                return { get_full_name = function()
                    return "app.battle.ReplayFlowMap"
                end }
            end
            assert(not adapter:context().offline_training)
            work.fields._FlowMap = nil
            assert(not adapter:context().offline_training)

            local candidate, scenario = require("sdk_fixture").new()
            for mode = 14, 18 do
                scenario.rule.fields.GameMode = mode
                assert(not candidate:context().offline_training)
            end
            scenario.rule.fields.GameMode = 0
            scenario.tm.fields._ViewUIWigetDict = nil
            assert(not candidate:context().offline_training)
        ''')

    def test_refresh_state_requires_explicit_false_before_input_mutation(self):
        self.lua.execute('''
            for _, value in ipairs({ false, 0 }) do
                local candidate, scenario = require("sdk_fixture").new()
                scenario.tm.fields._IsReqRefresh = value
                assert(candidate:context().offline_training)
                candidate:set_input(16)
                candidate:inject_input(2)
                assert(#scenario.p2.writes == 2 and #scenario.p1.writes == 0)
            end

            for _, case in ipairs({
                { value = true },
                { value = 1 },
                {},
                { value = 2 },
                { value = "false" },
                { value = {} },
            }) do
                local candidate, scenario = require("sdk_fixture").new()
                scenario.tm.fields._IsReqRefresh = case.value
                local context = candidate:context()
                local expected_error = "_IsReqRefresh is not a readable boolean"
                if case.value == true or case.value == 1 then
                    expected_error = "training refresh in progress"
                end

                assert(not context.offline_training and context.error == expected_error)
                candidate:set_input(16)
                candidate:inject_input(2)
                assert(#scenario.p2.writes == 0 and #scenario.p1.writes == 0)
            end
        ''')

    def test_each_training_readiness_flag_blocks_input_until_ready(self):
        self.lua.execute('''
            for _, case in ipairs({
                { owner = "work", field = "IsTransitioning", key = "transitioning", blocked = true },
                { owner = "map", field = "IsReloadAsset", key = "reloading", blocked = true },
                { owner = "manager", field = "_IsSetuped", key = "setup_finished", blocked = false },
                { owner = "manager", field = "_IsReqRefresh", key = "refresh_requested", blocked = true },
            }) do
                local candidate, scenario = require("sdk_fixture").new()
                local work = scenario.flow.fields.m_flow_work
                local owner = ({ work = work, map = work.fields._FlowMap, manager = scenario.tm })[case.owner]
                for _, value in ipairs({ case.blocked, case.blocked and 1 or 0 }) do
                    owner.fields[case.field] = value
                    local context = candidate:context()
                    assert(not context.offline_training)
                    assert(context.training_state[case.key] == case.blocked)
                    candidate:set_input(16)
                    candidate:inject_input(2)
                    assert(#scenario.p2.writes == 0)
                end

                owner.fields[case.field] = nil
                assert(not candidate:context().offline_training)
                candidate:inject_input(2)
                assert(#scenario.p2.writes == 0)
                owner.fields[case.field] = not case.blocked
                assert(candidate:context().offline_training)
                candidate:inject_input(2)
                assert(#scenario.p2.writes == 2 and #scenario.p1.writes == 0)
            end
        ''')

    def test_character_hook_reads_actual_control_types_and_clears_stale_values(self):
        self.lua.execute('''
            local hooks = {}
            sdk.find_type_definition = function(name)
                return {
                    get_method = function(_, method)
                        return name .. "." .. method
                    end,
                }
            end
            sdk.hook = function(method, before)
                hooks[method] = before
            end
            sdk.to_managed_object = function(value)
                return value
            end
            adapter:install_hooks(runtime, function(callback)
                callback()
                return true
            end, function()
                return true
            end)

            local ids, controls = { 32, 1 }, { 1, 0 }
            local mediator = {
                get_field = function(_, name)
                    assert(name == "PlayerType")
                    return ids and {
                        call = function(_, method, index)
                            assert(method == "GetValue")
                            return ids[index + 1]
                        end,
                    }
                end,
                call = function(_, method, index)
                    assert(method == "GetCommandType")
                    return controls[index + 1]
                end,
            }
            hooks["app.FBattleMediator.UpdateGameInfo"]({ [2] = mediator })
            assert(adapter.character_ids[1] == 32 and adapter.character_ids[2] == 1)
            assert(adapter.actual_control_types[1] == 1 and adapter.actual_control_types[2] == 0)
            controls[2] = nil
            hooks["app.FBattleMediator.UpdateGameInfo"]({ [2] = mediator })
            assert(adapter.actual_control_types[2] == nil)
            ids = nil
            hooks["app.FBattleMediator.UpdateGameInfo"]({ [2] = mediator })
            assert(next(adapter.character_ids) == nil and next(adapter.actual_control_types) == nil)
        ''')

    def test_shared_frame_preserves_partial_evidence_and_releases_each_side(self):
        self.prepare_complete_players()
        self.lua.execute('''
            adapter.hooks.input_hook = true
            runtime:set_enabled(true)
            for _, scenario in ipairs({ "missing", "changed" }) do
                runtime:submit({
                    schema = 1,
                    id = scenario,
                    op = "sequence",
                    args = { steps = { { p1_mask = 16, p2_mask = 32, frames = 2 } } },
                })
                runtime:before_tick()
                adapter:inject_input(1)
                if scenario == "changed" then
                    adapter:inject_input(2)
                    environment.p2.fields.pl_input_new = 8
                end
                runtime:after_tick()
                assert(runtime.active == nil and store.responses[scenario].status == "failed")
                local trace = store.traces[scenario]
                assert(#trace.samples == 1 and trace.samples[1].p1_applied_mask == 16)
                assert(environment.p1.fields.pl_input_new == 0)
                if scenario == "missing" then
                    assert(trace.samples[1].applied_input_callbacks == 0)
                else
                    assert(trace.samples[1].p2.pl_input_new == 8 and trace.samples[1].applied_mask == 32)
                    assert(environment.p2.fields.pl_input_new == 8)
                end
            end
        ''')

    def test_context_is_read_once_per_callback_and_rechecked_between_callbacks(self):
        self.prepare_complete_players()
        self.lua.execute('''
            local hooks, hook_storage = {}, {}
            local find_type = sdk.find_type_definition
            sdk.find_type_definition = function(name)
                if name == "gBattle" then
                    return find_type(name)
                end

                return {
                    get_method = function(_, method)
                        return name .. "." .. method
                    end,
                }
            end
            sdk.hook = function(method, before, after)
                hooks[method] = { before = before, after = after }
            end
            sdk.to_int64 = function(value)
                return value
            end
            thread = {
                get_hook_storage = function()
                    return hook_storage
                end,
            }
            adapter:install_hooks(runtime, function(callback)
                callback()
                return true
            end, function()
                return true
            end)

            runtime:set_enabled(true)
            runtime:submit({
                schema = 1,
                id = "callbacks",
                op = "sequence",
                args = { steps = { { mask = 16, frames = 3 } } },
            })
            local context_reads, widget_scans = 0, 0
            local read_context = adapter.context
            adapter.context = function(self)
                context_reads = context_reads + 1
                return read_context(self)
            end
            local read_manager_field = environment.tm.get_field
            environment.tm.get_field = function(self, key)
                if key == "_ViewUIWigetDict" then
                    widget_scans = widget_scans + 1
                end

                return read_manager_field(self, key)
            end

            local battle_hook = hooks["app.BattleFlow.UpdateFrameMain"]
            local input_hook = hooks["nBattle.cPlayer.pl_input_sub"]
            battle_hook.before({})
            input_hook.before({ [2] = environment.p2:get_address() })
            input_hook.after(0)
            battle_hook.after(0)
            assert(runtime.active and #runtime.active.samples == 1)
            assert(context_reads == 3 and widget_scans == 3)

            battle_hook.before({})
            local prior_writes = #environment.p2.writes
            environment.rule.fields.GameMode = 18
            input_hook.before({ [2] = environment.p2:get_address() })
            input_hook.after(0)
            assert(store.responses.callbacks.status == "failed")
            assert(store.responses.callbacks.result.reason == "context_lost")
            assert(#environment.p2.writes == prior_writes and #environment.p1.writes == 0)
        ''')


if __name__ == "__main__":
    unittest.main()
