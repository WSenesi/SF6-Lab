"""Validate native setup requests and readback with an isolated SDK double."""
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
class NativeSetupTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().native_path = str(ROOT / "mod/reframework/autorun/sf6_lab/native.lua")
        self.lua.execute('''
            local GameAdapter = {}
            local function need(value, message)
                if value == nil then
                    error(message or "missing SDK value", 0)
                end

                return value
            end

            assert(loadfile(native_path))()(GameAdapter, {
                need = need,
                number = function(value)
                    if type(value) == "number" then
                        return value
                    end
                end,
                boolean = function(value, field_name)
                    assert(type(value) == "boolean", field_name)
                    return value
                end,
            })

            local function object(fields, call)
                return {
                    fields = fields,
                    get_field = function(self, field_name)
                        return self.fields[field_name]
                    end,
                    set_field = function()
                        error("setup must not write managed fields", 0)
                    end,
                    call = call,
                }
            end

            environment = {
                calls = {},
                descriptor_reads = {},
                offline = true,
                hud_icons = { "<TYPEICON c>", "<TYPEICON c>" },
                enum_values = {},
            }
            for _, character_id in ipairs({ 0, 1, 2, 22, 23, 24, 25, 32, 33, 34, 101 }) do
                environment.enum_values[string.format("ESF_%03d", character_id)] = character_id
            end

            local player_data = {}
            local battle_fighters = {}
            local flow_fighters = {}
            for player_index, character_id in ipairs({ 1, 32 }) do
                player_data[player_index - 1] = object({
                    FighterID = character_id,
                    InputType = 1,
                    ColorID = player_index + 2,
                    CosutumeID = 2,
                    KeyConfigPreset = 0,
                    NegativeEdge = false,
                    LowStickSensitivity = false,
                    ManualPosX = 0,
                })
                for _, collection in ipairs({ battle_fighters, flow_fighters }) do
                    collection[player_index - 1] = object({
                        FighterId = character_id,
                        CommandType = 1,
                        Color = player_index + 2,
                        Costume = 2,
                        CtrlType = player_index == 1 and 0 or 3,
                        PadId = player_index == 1 and 0 or -1,
                    })
                end
            end

            local function descriptor(collection)
                return object({}, function(_, method, team_index, fighter_index)
                    assert(method == "getFighter" and fighter_index == 0)
                    assert(team_index == 0 or team_index == 1)
                    environment.descriptor_reads[#environment.descriptor_reads + 1] = team_index
                    return collection[team_index]
                end)
            end

            environment.manager = object({
                _IsSetuped = true,
                _IsReqRefresh = false,
                _tData = object({ SelectMenu = object({ PlayerDatas = player_data }) }),
                _BattleDesc = descriptor(battle_fighters),
            }, function(_, method, ...)
                error("unexpected training manager call: " .. method, 0)
            end)
            environment.flow_map = object({
                IsReloadAsset = false,
                m_desc = descriptor(flow_fighters),
            })
            environment.flow_work = object({
                IsTransitioning = false,
                _FlowMap = environment.flow_map,
            })
            local flow_manager = object({ m_flow_work = environment.flow_work })
            sdk = {
                get_managed_singleton = function(name)
                    assert(name == "app.bFlowManager")
                    return flow_manager
                end,
                find_type_definition = function(name)
                    assert(name == "app.EPlayerType")
                    return {
                        get_field = function(_, field_name)
                            local value = environment.enum_values[field_name]
                            if value == nil then
                                return nil
                            end

                            return {
                                is_static = function()
                                    return true
                                end,
                                get_data = function()
                                    return value
                                end,
                            }
                        end,
                    }
                end,
            }
            adapter = setmetatable({
                read_input_type_icons = function()
                    return environment.hud_icons
                end,
                begin_entry = function()
                    return { events = {} }
                end,
                open_fighter_selection = function()
                    table.insert(environment.calls, "open_fighter_selection")
                    if environment.apply_error then
                        error("native transition failed", 0)
                    end
                end,
                character_ids = { 1, 32 },
                actual_control_types = { 1, 1 },
                manager = function()
                    return environment.manager
                end,
                context = function()
                    local state = {
                        transitioning = environment.flow_work.fields.IsTransitioning == true
                            or environment.flow_work.fields.IsTransitioning == 1,
                        reloading = environment.flow_map.fields.IsReloadAsset == true
                            or environment.flow_map.fields.IsReloadAsset == 1,
                        setup_finished = environment.manager.fields._IsSetuped == true
                            or environment.manager.fields._IsSetuped == 1,
                        refresh_requested = environment.manager.fields._IsReqRefresh == true
                            or environment.manager.fields._IsReqRefresh == 1,
                    }
                    environment.last_training_state = state
                    return {
                        offline_training = environment.offline and not state.transitioning
                            and not state.reloading and state.setup_finished and not state.refresh_requested,
                        training_state = state,
                    }
                end,
            }, { __index = GameAdapter })
            environment.player_data = player_data
            environment.battle_fighters = battle_fighters
            environment.flow_fighters = flow_fighters

            function complete_control_change(control_type)
                player_data[1].fields.InputType = control_type
                battle_fighters[1].fields.CommandType = control_type
                flow_fighters[1].fields.CommandType = control_type
                adapter.actual_control_types[2] = control_type
                environment.hud_icons[2] = control_type == 0 and "<TYPEICON n>" or "<TYPEICON c>"
            end
        ''')

    def test_prepare_is_read_only_and_copies_the_requested_plan(self):
        self.lua.execute('''
            local args = { control_type = 0 }
            local plan = adapter:prepare_setup(args)
            assert(#environment.calls == 0)
            assert(plan.before.players[1].menu.character_id == 1)
            assert(plan.before.players[2].actual.control_type == 1)
            assert(plan.desired[1].control_type == 1 and plan.desired[2].control_type == 0)
            assert(plan.desired[2].color_id == 4 and plan.desired[2].costume_id == 2)
            assert(#environment.descriptor_reads == 4)
            assert(environment.descriptor_reads[1] == 0 and environment.descriptor_reads[3] == 1)
            args.control_type = 1
            plan.desired[2].color_id = 9
            assert(plan.requested.control_type == 0)
            assert(plan.before.players[2].menu.color_id == 4)
            assert(environment.player_data[1].fields.InputType == 1)
        ''')

    def test_changed_configuration_requests_one_native_fighter_select(self):
        self.lua.execute('''
            local plan = adapter:prepare_setup({ control_type = 0 })
            adapter:apply_setup(plan)
            assert(#environment.calls == 1 and plan.selection)
            assert(environment.calls[1] == "open_fighter_selection")
            assert(environment.player_data[0].fields.FighterID == 1)
        ''')

    def test_snapshot_reuses_context_flags_without_a_second_native_read(self):
        self.lua.execute('''
            for _, object in ipairs({ environment.manager, environment.flow_work, environment.flow_map }) do
                local get_field = object.get_field
                object.get_field = function(self, name)
                    assert(name ~= "_IsSetuped" and name ~= "_IsReqRefresh"
                        and name ~= "IsTransitioning" and name ~= "IsReloadAsset")
                    return get_field(self, name)
                end
            end

            local plan = adapter:prepare_setup({ control_type = 0 })
            assert(plan.before.flags == environment.last_training_state)
            local check = adapter:check_setup(plan)
            assert(check.ready and check.snapshot.flags == environment.last_training_state)
        ''')

    def test_character_change_resets_appearance_defaults_but_retains_other_settings(self):
        self.lua.execute('''
            local plan = adapter:prepare_setup({ character_id = 2 })
            assert(plan.desired[2].color_id == 0 and plan.desired[2].costume_id == 0)
            assert(plan.desired[2].control_type == 1 and plan.desired[2].key_config_preset == 0)
            adapter:apply_setup(plan)
            assert(#environment.calls == 1 and plan.selection)

            local same = adapter:prepare_setup({ character_id = 32 })
            assert(same.desired[2].color_id == 4 and same.desired[2].costume_id == 2)
            adapter:apply_setup(same)
            assert(#environment.calls == 1 and not same.selection)
            local explicit = adapter:prepare_setup({ character_id = 2, color_id = 3, costume_id = 1 })
            assert(explicit.desired[2].color_id == 3 and explicit.desired[2].costume_id == 1)
        ''')

    def test_rejects_roster_placeholders_and_absent_enum_values(self):
        self.lua.execute('''
            for _, character_id in ipairs({ 0, 23, 24, 34, 101 }) do
                assert(not pcall(adapter.prepare_setup, adapter, { character_id = character_id }))
            end

            environment.enum_values.ESF_002 = nil
            assert(not pcall(adapter.prepare_setup, adapter, { character_id = 2 }))
            environment.enum_values.ESF_002 = 1
            assert(not pcall(adapter.prepare_setup, adapter, { character_id = 2 }))
            assert(#environment.calls == 0)
        ''')

    def test_prepare_rejects_disagreement_between_menu_actual_and_each_descriptor(self):
        self.lua.execute('''
            for _, collection in ipairs({ environment.battle_fighters, environment.flow_fighters }) do
                collection[1].fields.FighterId = 1
                assert(not pcall(adapter.prepare_setup, adapter, { control_type = 0 }))
                collection[1].fields.FighterId = 32
                collection[1].fields.Color = 9
                assert(not pcall(adapter.prepare_setup, adapter, { control_type = 0 }))
                collection[1].fields.Color = 4
            end

            adapter.actual_control_types[2] = 0
            assert(not pcall(adapter.prepare_setup, adapter, { control_type = 0 }))
            assert(#environment.calls == 0)
        ''')

    def test_check_requires_actual_and_both_descriptors_not_just_menu_configuration(self):
        self.lua.execute('''
            local plan = adapter:prepare_setup({ control_type = 0 })
            environment.player_data[1].fields.InputType = 0
            local check = adapter:check_setup(plan)
            assert(check.ready and not check.matched and check.p1_preserved)
            adapter.actual_control_types[2] = 0
            assert(not adapter:check_setup(plan).matched)
            environment.battle_fighters[1].fields.CommandType = 0
            assert(not adapter:check_setup(plan).matched)
            environment.flow_fighters[1].fields.CommandType = 0
            assert(not adapter:check_setup(plan).matched)
            environment.hud_icons = nil
            assert(not adapter:check_setup(plan).matched)
            environment.hud_icons = { "<TYPEICON c>", "<TYPEICON n>" }
            check = adapter:check_setup(plan)
            assert(check.ready and check.matched and check.p1_preserved)
            assert(check.snapshot.hud_input_icons[2] == "<TYPEICON n>")
        ''')

    def test_unavailable_transition_and_reload_are_pending_without_writes(self):
        self.lua.execute('''
            local plan = adapter:prepare_setup({ control_type = 0 })
            environment.flow_work.fields.IsTransitioning = 1
            assert(not adapter:check_setup(plan).ready)
            assert(not pcall(adapter.prepare_setup, adapter, { control_type = 0 }))
            environment.flow_work.fields.IsTransitioning = 0
            environment.flow_map.fields.IsReloadAsset = true
            assert(not adapter:check_setup(plan).ready)
            environment.flow_map.fields.IsReloadAsset = 0
            assert(adapter:check_setup(plan).ready)
            environment.manager.fields._IsSetuped = 0
            assert(not adapter:check_setup(plan).ready)
            environment.manager.fields._IsSetuped = 1
            environment.manager.fields._IsReqRefresh = 1
            assert(not adapter:check_setup(plan).ready)
            environment.manager.fields._IsReqRefresh = 0
            assert(adapter:check_setup(plan).ready)
            environment.manager.fields._BattleDesc = nil
            local unavailable = adapter:check_setup(plan)
            assert(not unavailable.ready and unavailable.snapshot.error)
            environment.offline = false
            assert(not adapter:check_setup(plan).ready)
            assert(#environment.calls == 0)
        ''')

    def test_check_detects_all_p1_menu_changes_and_control_ownership_changes(self):
        self.lua.execute('''
            local plan = adapter:prepare_setup({ control_type = 0 })
            complete_control_change(0)
            for field_name, original in pairs(environment.player_data[0].fields) do
                if type(original) == "boolean" then
                    environment.player_data[0].fields[field_name] = not original
                else
                    environment.player_data[0].fields[field_name] = original + 1
                end

                assert(not adapter:check_setup(plan).p1_preserved, field_name)
                environment.player_data[0].fields[field_name] = original
            end

            for _, collection in ipairs({ environment.battle_fighters, environment.flow_fighters }) do
                for _, field_name in ipairs({ "CtrlType", "PadId" }) do
                    local original = collection[0].fields[field_name]
                    collection[0].fields[field_name] = original + 1
                    assert(not adapter:check_setup(plan).p1_preserved, field_name)
                    collection[0].fields[field_name] = original
                end
            end

            adapter.character_ids[1] = 2
            assert(not adapter:check_setup(plan).p1_preserved)
            adapter.character_ids[1] = 1
            assert(adapter:check_setup(plan).p1_preserved)
        ''')

    def test_native_failure_does_not_retry_or_call_lower_level_transition_methods(self):
        self.lua.execute('''
            local plan = adapter:prepare_setup({ control_type = 0 })
            environment.apply_error = true
            assert(not pcall(adapter.apply_setup, adapter, plan))
            assert(#environment.calls == 1)
        ''')


if __name__ == "__main__":
    unittest.main()
