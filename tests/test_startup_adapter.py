"""Check startup observations and completion boundaries with isolated SDK objects."""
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
class StartupAdapterTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().startup_path = str(ROOT / "mod/reframework/autorun/sf6_lab/startup.lua")
        self.lua.execute('''
            environment = {
                singletons = {},
                native_calls = {},
                now = 1000,
                setup_checks = 0,
                context = { offline_training = false },
            }
            os.time = function()
                return environment.now
            end

            function object(name, fields)
                return {
                    fields = fields or {},
                    get_field = function(self, field_name)
                        return self.fields[field_name]
                    end,
                    get_type_definition = function()
                        return {
                            get_full_name = function()
                                return name
                            end,
                        }
                    end,
                    call = function(_, method, ...)
                        environment.native_calls[#environment.native_calls + 1] = {
                            method = method,
                            arguments = { ... },
                        }
                        error("unexpected navigation call: " .. method)
                    end,
                    set_field = function(_, field_name)
                        environment.native_calls[#environment.native_calls + 1] = { field = field_name }
                        error("unexpected native write: " .. field_name)
                    end,
                }
            end

            function set_ui_flows(names)
                local handles = {}
                for index, name in ipairs(names) do
                    handles[index - 1] = object("app.UIFlowHandle", {
                        ["<Param>k__BackingField"] = object(name),
                    })
                end

                environment.handles = object("System.Collections.Generic.List", {
                    _items = handles,
                    _size = #names,
                })
                environment.singletons["app.UIFlowManager"] = object("app.UIFlowManager", {
                    _Handles = environment.handles,
                })
            end

            sdk = {
                get_managed_singleton = function(name)
                    return environment.singletons[name]
                end,
            }
            local GameAdapter = {}
            assert(loadfile(startup_path))()(GameAdapter)
            adapter = setmetatable({}, { __index = GameAdapter })

            function adapter:context()
                return environment.context
            end

            function adapter:prepare_setup(arguments)
                assert(next(arguments) == nil)
                environment.setup_checks = environment.setup_checks + 1
                if environment.setup_error then
                    error(environment.setup_error)
                end

                return { before = { players = {} } }
            end
        ''')

    def prepare_title_state(self):
        self.lua.execute('''
            set_ui_flows({ "app.menu.UIFlowTitle.Param" })
            environment.title_state = object("app.menu.UIFlowTitle.FlowMain.Wait")
            environment.title_state.call = function(_, method, ...)
                environment.native_calls[#environment.native_calls + 1] = {
                    method = method,
                    arguments = { ... },
                }
                if environment.title_error then
                    error(environment.title_error)
                end
            end

            environment.title_element = object("app.UIFlowManager.Element", {
                _Curt = environment.title_state,
            })
            environment.handles.fields._items[0].fields["<Element>k__BackingField"] =
                environment.title_element
        ''')

    def prepare_menu_route(self, route):
        self.lua.globals().test_route = route
        self.lua.execute('''
            local enums = {
                ["app.ModeSelectTimelineCtrl.ModeType"] = { FG = 2 },
                ["app.esports.EFGModeCategory"] = { Practice = 13 },
                ["app.esports.EFGModeType"] = { Training = 17 },
                ["app.InputDigitalFlag"] = { Trigger = 2 },
            }
            sdk.find_type_definition = function(name)
                return {
                    get_field = function(_, field_name)
                        return {
                            get_data = function()
                                return assert(enums[name][field_name])
                            end,
                        }
                    end,
                }
            end
            environment.selection_calls = 0
            environment.confirm_calls = 0
            environment.menu_calls = 0
            environment.menu_actions = {}
            environment.selection_enabled = true
            environment.input_enabled = true
            environment.selection = 0

            if test_route == "mode" then
                set_ui_flows({ "app.UIFlowModeSelectHit.Param" })
                local param = environment.handles.fields._items[0].fields["<Param>k__BackingField"]
                param.fields.SimpleList = {
                    call = function(_, method, index)
                        if method == "CanSelect(System.Int32)" then
                            assert(index == 2)
                            return environment.selection_enabled
                        elseif method == "set_SelectedIndex" then
                            assert(index == 2)
                            environment.selection_calls = environment.selection_calls + 1
                        else
                            assert(method == "get_SelectedIndex")
                            return environment.selection
                        end
                    end,
                }
                local wait_state = object("app.UIFlowModeSelectHit.Wait")
                wait_state.call = function(_, method, ...)
                    assert(method == "EventDecide" and select("#", ...) == 0)
                    environment.confirm_calls = environment.confirm_calls + 1
                end
                environment.handles.fields._items[0].fields["<Element>k__BackingField"] =
                    object("app.UIFlowManager.Element", { _Curt = wait_state })
                local main_flow = object("app.menu.ModeSelectMain")
                main_flow.call = function(_, method)
                    assert(method == "get_IsDecideInputWait")
                    return environment.input_enabled
                end
                environment.singletons["app.bFlowManager"] = object("app.bFlowManager", {
                    m_flow_work = object("app.bFlowWork", { MainFlow = main_flow }),
                })
            else
                assert(test_route == "training")
                set_ui_flows({ "app.menu.UIFlowFGMainMenuList.Param" })
                local param = environment.handles.fields._items[0].fields["<Param>k__BackingField"]
                environment.menu_param = param
                param.fields.modeSelect = 12
                environment.menu_main_state = object("app.menu.UIFlowFGMainMenuList.Main")
                environment.menu_element = object("app.UIFlowManager.Element", {
                    _Curt = environment.menu_main_state,
                })
                environment.handles.fields._items[0].fields["<Element>k__BackingField"] =
                    environment.menu_element
                environment.selected_data = object("app.menu.ModeTypeData", { ModeType = 0, Enable = false })
                param.call = function(_, method)
                    environment.menu_calls = environment.menu_calls + 1
                    assert(method == "GetSelectData")
                    return environment.selected_data
                end
                param.fields.UIAgent = {
                    call = function(_, method, flag)
                        environment.menu_calls = environment.menu_calls + 1
                        if method == "get_IsEnableInput" then
                            return environment.input_enabled
                        end

                        assert(flag == 2)
                        environment.menu_actions[#environment.menu_actions + 1] = method
                        if method == "InputDecide" then
                            environment.confirm_calls = environment.confirm_calls + 1
                        else
                            assert(method == "InputTabBack" or method == "InputTabNext" or method == "InputDown")
                            environment.selection_calls = environment.selection_calls + 1
                        end
                    end,
                }
            end
        ''')

    def prepare_side_selection(self):
        self.lua.execute('''
            set_ui_flows({ "app.UIFlowSideSelect.Param" })
            environment.side_position = "DEFAULT"
            environment.side_actions = {}
            environment.side_param = environment.handles.fields._items[0].fields["<Param>k__BackingField"]
            environment.side_param.fields.UserIndex = 0
            environment.side_param.fields.ArrPadIconCtrl = {
                [0] = {
                    call = function(_, method)
                        assert(method == "get_PlayState")
                        return environment.side_position
                    end,
                },
                [1] = {
                    call = function()
                        error("a different controller must not establish P1 ownership")
                    end,
                },
            }
            environment.side_param.fields.UIAgent = {
                call = function(_, method, flag)
                    assert(method == "InputLeft" and flag == 2)
                    environment.side_actions[#environment.side_actions + 1] = method
                end,
            }
            local main_state = object("app.UIFlowSideSelect.Main")
            main_state.call = function(_, method, ...)
                assert(method == "EventDecide" and select("#", ...) == 0)
                environment.side_actions[#environment.side_actions + 1] = method
            end
            environment.handles.fields._items[0].fields["<Element>k__BackingField"] =
                object("app.UIFlowManager.Element", { _Curt = main_state })
            sdk.find_type_definition = function(name)
                assert(name == "app.InputDigitalFlag")
                return {
                    get_field = function(_, field_name)
                        assert(field_name == "Trigger")
                        return {
                            get_data = function()
                                return 2
                            end,
                        }
                    end,
                }
            end
        ''')

    def prepare_stage_selection(self):
        self.lua.execute('''
            set_ui_flows({ "app.menu.UIFlowStageSelectTitle.Param", "app.menu.UIFlowStageSelect.Param" })
            environment.stage_handle = environment.handles.fields._items[1]
            environment.stage_param = environment.stage_handle.fields["<Param>k__BackingField"]
            environment.stage_param.fields.IsActive = true
            environment.stage_id = 23
            environment.stage_reads = 0
            environment.stage_confirms = 0
            environment.stage_input_enabled = true
            environment.stage_param.call = function(_, method)
                assert(method == "get_SelectedStageId")
                environment.stage_reads = environment.stage_reads + 1
                return environment.stage_id
            end
            environment.stage_param.fields["<Agent>k__BackingField"] = {
                call = function(_, method, flag)
                    if method == "get_IsEnableInput" then
                        return environment.stage_input_enabled
                    end

                    assert(method == "InputDecide" and flag == 2)
                    environment.stage_confirms = environment.stage_confirms + 1
                end,
            }
            environment.stage_show_state = object("app.menu.UIFlowStageSelect.Show")
            environment.stage_element = object("app.UIFlowManager.Element", { _Curt = environment.stage_show_state })
            environment.stage_handle.fields["<Element>k__BackingField"] = environment.stage_element
            environment.stage_work = object("app.bFlowWork", {
                MainFlow = object("app.battle.bBattleStageSelectFlow"),
            })
            environment.singletons["app.bFlowManager"] = object("app.bFlowManager", {
                m_flow_work = environment.stage_work,
            })
            sdk.find_type_definition = function(name)
                assert(name == "app.InputDigitalFlag")
                return {
                    get_field = function(_, field_name)
                        assert(field_name == "Trigger")
                        return {
                            get_data = function()
                                return 2
                            end,
                        }
                    end,
                }
            end
        ''')

    def prepare_fighter_selection(self):
        self.lua.execute('''
            set_ui_flows({ "app.UIFlowUI10501.PlayerParam", "app.UIFlowUI10501.PlayerParam" })
            environment.fighter_ids = { [0] = 32, [1] = 1 }
            environment.fighter_confirms = { [0] = 0, [1] = 0 }
            environment.fighter_input_enabled = { [0] = true, [1] = true }
            environment.fighter_elements = {}
            environment.fighter_select_state = object("app.UIFlowUI10501.PlayerParam.Select")
            environment.fighter_hidden_state = object("app.UIFlowUI10501.PlayerParam.NoDraw")
            for team_id = 0, 1 do
                local handle = environment.handles.fields._items[team_id]
                local param = handle.fields["<Param>k__BackingField"]
                param.call = function(_, method)
                    if method == "get_PlayerIndex" then
                        return 0
                    elseif method == "get_TeamId" then
                        return team_id
                    end

                    assert(method == "get_FighterId")
                    return environment.fighter_ids[team_id]
                end
                param.fields["<Agent>k__BackingField"] = {
                    call = function(_, method, flag)
                        if method == "get_IsEnableInput" then
                            return environment.fighter_input_enabled[team_id]
                        end

                        assert(method == "InputDecide" and flag == 2)
                        environment.fighter_confirms[team_id] = environment.fighter_confirms[team_id] + 1
                    end,
                }
                local element = object("app.UIFlowManager.Element", {
                    _Curt = environment.fighter_select_state,
                })
                environment.fighter_elements[team_id] = element
                handle.fields["<Element>k__BackingField"] = element
            end

            environment.singletons["app.bFlowManager"] = object("app.bFlowManager", {
                m_flow_work = object("app.bFlowWork", {
                    MainFlow = object("app.battle.bBattleFighterSelectFlow"),
                }),
            })
            sdk.find_type_definition = function(name)
                assert(name == "app.InputDigitalFlag")
                return {
                    get_field = function(_, field_name)
                        assert(field_name == "Trigger")
                        return {
                            get_data = function()
                                return 2
                            end,
                        }
                    end,
                }
            end
        ''')

    def prepare_fighter_settings(self):
        self.prepare_fighter_selection()
        self.lua.execute('''
            set_ui_flows({ "app.UIFlowUI10505.Param", "app.UIFlowUI10505.Param" })
            environment.setting_params = {}
            environment.setting_confirms = { [0] = 0, [1] = 0 }
            environment.setting_input_enabled = { [0] = true, [1] = true }
            for team_id = 0, 1 do
                local handle = environment.handles.fields._items[team_id]
                local param = handle.fields["<Param>k__BackingField"]
                environment.setting_params[team_id] = param
                param.fields = {
                    mIsActive = true,
                    mTeamId = team_id,
                    mPlayerIndex = 0,
                    _FighterId = environment.fighter_ids[team_id],
                    ["<_cacheColorId>k__BackingField"] = 5 + team_id,
                    ["<_cacheCostumeId>k__BackingField"] = 2,
                    ["<Agent>k__BackingField"] = {
                        call = function(_, method, flag)
                            if method == "get_IsEnableInput" then
                                return environment.setting_input_enabled[team_id]
                            end

                            assert(method == "InputDecide" and flag == 2)
                            environment.setting_confirms[team_id] = environment.setting_confirms[team_id] + 1
                        end,
                    },
                }
                handle.fields["<Element>k__BackingField"] = object("app.UIFlowManager.Element", {
                    _Curt = object("app.UIFlowUI10505.CharaSetting"),
                })
            end
        ''')

    def test_setup_applies_only_the_selector_and_queues_mode_before_reselection(self):
        self.prepare_fighter_selection()
        self.lua.execute('''
            local work = environment.singletons["app.bFlowManager"].fields.m_flow_work
            work.fields._FlowMap = object("app.battle.TrainingFlowMap")
            work.fields.MainFlow = object("app.battle.bBattleFlow")
            local calls = {}
            local menu = { call = function(_, method, ...)
                table.insert(calls, method)
                if method == "ChangeControlType" then
                    local team, mode, unchanged = ...
                    assert(team == 1 and mode == 0 and unchanged == false)
                else
                    assert(method == "CharacterSelect")
                end
            end }
            function adapter:manager()
                return { call = function(_, method)
                    assert(method == "get_MenuFunc")
                    return menu
                end }
            end
            function adapter:training_function(name)
                assert(name == "app.training.tf_SelectMenu")
                return { call = function(_, method)
                    assert(method == "bApply")
                    table.insert(calls, method)
                end }
            end

            adapter:open_fighter_selection({
                before = { players = { [2] = { menu = { control_type = 1 } } } },
                desired = { [2] = { control_type = 0 } },
            })
            assert(table.concat(calls, ",") == "ChangeControlType,CharacterSelect,bApply")
        ''')

    def test_costume_and_color_use_indices_from_the_selected_costume(self):
        self.prepare_fighter_settings()
        self.lua.execute('''
            local state = adapter:begin_entry()
            state.fighter_settings_decided[0] = true
            local costume, color = 0, 0
            environment.setting_params[1].call = function(_, method, value)
                if method == "GetCostumeId" then
                    return costume
                elseif method == "GetColorId" then
                    return color
                elseif method == "GetCostumeIndex" then
                    assert(value == 4)
                    return 2
                elseif method == "setCostume" then
                    assert(value == 2)
                    costume = 4
                elseif method == "GetColorIndex" then
                    assert(value == 5 and costume == 4)
                    return 1
                else
                    assert(method == "setColor" and value == 1)
                    color = 5
                end
            end

            adapter:poll_setup_selection(state, { [2] = { character_id = 1, costume_id = 4, color_id = 5 } })
            assert(environment.setting_confirms[0] == 0 and environment.setting_confirms[1] == 1)
        ''')

    def test_early_boot_observation_accepts_absent_singletons(self):
        self.lua.execute('''
            local snapshot = adapter:flow_status()
            assert(snapshot.flow_map == nil and snapshot.main_flow == nil)
            assert(snapshot.top_ui == nil and #snapshot.ui_flows == 0)
            assert(snapshot.training.offline_training == false)
            local update = adapter:poll_entry(adapter:begin_entry())
            assert(update.status == "running" and update.result.stage == "waiting_for_game")
            assert(#environment.native_calls == 0)
        ''')

    def test_flow_stack_ignores_unused_backing_array_capacity(self):
        self.lua.execute('''
            set_ui_flows({ "mock.BlockingDialog", "app.UIStartMenu.FlowParam" })
            environment.handles.fields._items[2] = object("app.UIFlowHandle", {
                ["<Param>k__BackingField"] = object("mock.StaleFlow"),
            })
            local map = object("app.battle.TrainingFlowMap")
            local main_flow = object("app.bBootFlow")
            environment.singletons["app.bFlowManager"] = object("app.bFlowManager", {
                m_flow_work = object("app.bFlowWork", {
                    _FlowMap = map,
                    MainFlow = main_flow,
                    _SceneId = 7,
                    IsTransitioning = true,
                }),
            })

            local snapshot = adapter:flow_status()
            assert(#snapshot.ui_flows == 2 and snapshot.top_ui == "mock.BlockingDialog")
            assert(snapshot.ui_flows[2] == "app.UIStartMenu.FlowParam")
            assert(snapshot.flow_map == "app.battle.TrainingFlowMap")
            assert(snapshot.main_flow == "app.bBootFlow")
            assert(snapshot.scene_id == 7 and snapshot.transitioning == true)
            assert(#environment.native_calls == 0)
        ''')

    def test_unknown_modal_never_receives_navigation_or_falls_through(self):
        self.lua.execute('''
            set_ui_flows({ "mock.UnknownDialog", "app.menu.UIFlowTitle.Param" })
            local state = adapter:begin_entry()
            for _ = 1, 3 do
                local update = adapter:poll_entry(state)
                assert(update.status ~= "completed")
                assert(update.result.last_snapshot.top_ui == "mock.UnknownDialog")
            end

            assert(#environment.native_calls == 0 and environment.setup_checks == 0)
        ''')

    def test_entry_cancels_ready_mail_list_once_then_resumes_mode_selection(self):
        self.lua.execute('''
            set_ui_flows({ "app.UIFlowMailBox.UIFlowParam" })
            environment.singletons["app.bFlowManager"] = object("manager", {
                m_flow_work = object("work", { MainFlow = object("app.menu.ModeSelectMain") }),
            })
            local handle = environment.handles.fields._items[0]
            local element = object("element", { _Curt = object("app.UIFlowMailBox.UIFlowMailText") })
            handle.fields["<Element>k__BackingField"] = element
            local delegates = object("app.UIFlowMailBox.UIFlowMailList.InputDelegates")
            local calls = 0
            delegates.call = function(_, method)
                assert(method == "EventCancel")
                calls = calls + 1
            end
            local agent = object("app.UIAgent", { ["<InputDelegates>k__BackingField"] = delegates })
            local enabled = true
            agent.call = function(_, method)
                assert(method == "get_IsEnableInput")
                return enabled
            end
            handle.fields["<Param>k__BackingField"].fields["<Agent>k__BackingField"] = agent
            state = adapter:begin_entry()
            adapter:poll_entry(state)
            enabled = false
            element.fields._Curt = object("app.UIFlowMailBox.UIFlowMailList")
            adapter:poll_entry(state)
            assert(calls == 0)
            enabled = true
            adapter:poll_entry(state)
            adapter:poll_entry(state)
            assert(calls == 1 and state.events[#state.events].action == "mailbox.EventCancel")
        ''')
        self.prepare_menu_route("mode")
        self.lua.execute('''
            adapter:poll_entry(state)
            assert(state.mode_selected)
        ''')

    def test_incompatible_battle_mode_fails_before_any_title_navigation(self):
        for context_error in ("online mode", "network mode incompatible with offline training"):
            with self.subTest(context_error=context_error):
                self.setUp()
                self.prepare_title_state()
                self.lua.globals().context_error = context_error
                self.lua.execute('''
                    environment.context.error = context_error
                    local state = adapter:begin_entry()
                    local update = adapter:poll_entry(state)
                    assert(update.status == "failed" and update.error == "entry_unsupported_battle_mode")
                    assert(update.result.last_snapshot.training.error == context_error)
                    assert(state.cancelled and state.last_result == update.result)
                    environment.context.error = nil
                    assert(adapter:poll_entry(state).status == "unknown")
                    assert(#environment.native_calls == 0 and environment.setup_checks == 0)
                ''')

    def test_cancellation_prevents_completion_even_if_training_appears(self):
        self.lua.execute('''
            local state = adapter:begin_entry()
            adapter:cancel_entry(state)
            environment.context.offline_training = true
            for _ = 1, 3 do
                local update = adapter:poll_entry(state)
                assert(update.status == "unknown" and update.error == "entry_cancelled")
            end

            assert(#environment.native_calls == 0 and environment.setup_checks == 0)
        ''')

    def test_elapsed_timeout_finishes_without_battle_ticks_or_navigation(self):
        self.lua.execute('''
            local state = adapter:begin_entry()
            environment.now = environment.now + 180
            local update = adapter:poll_entry(state)
            assert(update.status == "unknown" and update.error == "entry_timeout")
            assert(update.result.elapsed_seconds == 180)
            assert(update.result.last_snapshot.training.offline_training == false)
            assert(#environment.native_calls == 0)
        ''')

    def test_timeout_does_not_dispatch_a_title_action_on_the_final_poll(self):
        self.prepare_title_state()
        self.lua.execute('''
            local state = adapter:begin_entry()
            environment.now = environment.now + 180
            local update = adapter:poll_entry(state)
            assert(update.status == "unknown" and update.error == "entry_timeout")
            assert(#environment.native_calls == 0)
        ''')

    def test_title_confirmation_uses_the_wait_state_once(self):
        self.prepare_title_state()
        self.lua.execute('''
            local state = adapter:begin_entry()
            for _ = 1, 3 do
                assert(adapter:poll_entry(state).status == "running")
            end

            assert(#environment.native_calls == 1)
            local call = environment.native_calls[1]
            assert(call.method == "EventDecide" and #call.arguments == 1)
            assert(call.arguments[1] == false)
        ''')

    def test_cancel_prevents_a_later_title_confirmation(self):
        self.prepare_title_state()
        self.lua.execute('''
            local state = adapter:begin_entry()
            adapter:cancel_entry(state)
            assert(adapter:poll_entry(state).status == "unknown")
            assert(#environment.native_calls == 0)
        ''')

    def test_title_flow_requires_the_exact_confirmation_state(self):
        self.prepare_title_state()
        self.lua.execute('''
            environment.title_element.fields._Curt = object("mock.LoadingTitleState")
            local state = adapter:begin_entry()
            assert(adapter:poll_entry(state).status == "running")
            assert(#environment.native_calls == 0)
            environment.title_element.fields._Curt = environment.title_state
            assert(adapter:poll_entry(state).status == "running")
            assert(#environment.native_calls == 1)
        ''')

    def test_title_native_exception_does_not_reissue_the_action(self):
        self.prepare_title_state()
        self.lua.execute('''
            environment.title_error = "native title transition threw"
            local state = adapter:begin_entry()
            assert(not pcall(adapter.poll_entry, adapter, state))
            assert(state.last_result.events[#state.last_result.events].action == "title.EventDecide")
            adapter:poll_entry(state)
            assert(#environment.native_calls == 1)
        ''')

    def test_mode_selection_waits_for_readback_and_input_readiness_before_one_confirmation(self):
        self.prepare_menu_route("mode")
        self.lua.execute('''
            local state = adapter:begin_entry()
            adapter:poll_entry(state)
            assert(environment.selection_calls == 1 and environment.confirm_calls == 0)
            adapter:poll_entry(state)
            assert(environment.confirm_calls == 0)
            environment.selection = 2
            environment.input_enabled = false
            adapter:poll_entry(state)
            assert(environment.confirm_calls == 0)
            environment.input_enabled = true
            adapter:poll_entry(state)
            adapter:poll_entry(state)
            assert(environment.selection_calls == 1 and environment.confirm_calls == 1)
        ''')

    def test_training_menu_uses_readback_to_navigate_once_per_selection(self):
        self.prepare_menu_route("training")
        self.lua.execute('''
            local state = adapter:begin_entry()
            environment.input_enabled = false
            adapter:poll_entry(state)
            assert(environment.selection_calls == 0 and environment.confirm_calls == 0)
            environment.input_enabled = true
            adapter:poll_entry(state)
            assert(environment.selection_calls == 1 and environment.confirm_calls == 0)
            adapter:poll_entry(state)
            assert(environment.selection_calls == 1)
            environment.menu_param.fields.modeSelect = 14
            adapter:poll_entry(state)
            environment.menu_param.fields.modeSelect = 13
            adapter:poll_entry(state)
            assert(environment.selection_calls == 3 and environment.confirm_calls == 0)
            environment.selected_data.fields.ModeType = 17
            environment.selected_data.fields.Enable = true
            adapter:poll_entry(state)
            adapter:poll_entry(state)
            assert(environment.selection_calls == 3 and environment.confirm_calls == 1)
            assert(table.concat(environment.menu_actions, ",") == "InputTabNext,InputTabBack,InputDown,InputDecide")
        ''')

    def test_training_menu_disabled_target_is_not_confirmed(self):
        self.prepare_menu_route("training")
        self.lua.execute('''
            environment.menu_param.fields.modeSelect = 13
            environment.selected_data.fields.ModeType = 17
            environment.selected_data.fields.Enable = false
            local succeeded, message = pcall(adapter.poll_entry, adapter, adapter:begin_entry())
            assert(not succeeded and message:find("disabled"))
            assert(environment.selection_calls == 0 and environment.confirm_calls == 0)
        ''')

    def test_training_menu_cycle_stops_before_repeating_a_navigation_action(self):
        self.prepare_menu_route("training")
        self.lua.execute('''
            environment.menu_param.fields.modeSelect = 13
            local state = adapter:begin_entry()
            adapter:poll_entry(state)
            environment.selected_data.fields.ModeType = 1
            adapter:poll_entry(state)
            environment.selected_data.fields.ModeType = 0
            local succeeded, message = pcall(adapter.poll_entry, adapter, state)
            assert(not succeeded and message:find("Training not found"))
            assert(environment.selection_calls == 2 and environment.confirm_calls == 0)
        ''')

    def test_training_menu_does_not_navigate_during_tips_initialization(self):
        self.prepare_menu_route("training")
        self.lua.execute('''
            environment.menu_element.fields._Curt = object("app.menu.UIFlowFGMainMenuList.EnterFGTipsCheck")
            local state = adapter:begin_entry()
            for _ = 1, 3 do
                assert(adapter:poll_entry(state).status == "running")
            end

            assert(environment.input_enabled and environment.menu_calls == 0)
            assert(environment.selection_calls == 0 and environment.confirm_calls == 0)
            environment.menu_element.fields._Curt = environment.menu_main_state
            adapter:poll_entry(state)
            assert(environment.selection_calls == 1 and environment.confirm_calls == 0)
        ''')

    def test_cancel_or_timeout_between_selection_and_confirmation_stops_both_routes(self):
        for route in ("mode", "training"):
            for stop_reason in ("cancel", "timeout"):
                with self.subTest(route=route, stop_reason=stop_reason):
                    self.setUp()
                    self.prepare_menu_route(route)
                    self.lua.globals().stop_reason = stop_reason
                    self.lua.execute('''
                        local state = adapter:begin_entry()
                        adapter:poll_entry(state)
                        environment.selection = 2
                        if environment.selected_data then
                            environment.menu_param.fields.modeSelect = 13
                            environment.selected_data.fields.ModeType = 17
                            environment.selected_data.fields.Enable = true
                        end

                        if stop_reason == "cancel" then
                            adapter:cancel_entry(state)
                        else
                            environment.now = environment.now + 180
                        end

                        assert(adapter:poll_entry(state).status == "unknown")
                        assert(environment.selection_calls == 1 and environment.confirm_calls == 0)
                    ''')

    def test_unavailable_fighting_ground_is_an_error_without_confirmation(self):
        self.prepare_menu_route("mode")
        self.lua.execute('''
            environment.selection_enabled = false
            local state = adapter:begin_entry()
            local succeeded, message = pcall(adapter.poll_entry, adapter, state)
            assert(not succeeded and type(message) == "string")
            assert(environment.confirm_calls == 0)
        ''')

    def test_side_selection_waits_for_stable_p1_position_before_confirming_once(self):
        self.prepare_side_selection()
        self.lua.execute('''
            local state = adapter:begin_entry()
            environment.side_position = "POS_2P"
            adapter:poll_entry(state)
            adapter:poll_entry(state)
            assert(#environment.side_actions == 1)
            environment.side_position = "MOVE_LEFT"
            adapter:poll_entry(state)
            assert(#environment.side_actions == 1)
            environment.side_position = "DEFAULT"
            adapter:poll_entry(state)
            adapter:poll_entry(state)
            assert(#environment.side_actions == 2)
            environment.side_position = "POS_1P"
            adapter:poll_entry(state)
            adapter:poll_entry(state)
            assert(table.concat(environment.side_actions, ",") == "InputLeft,InputLeft,EventDecide")
        ''')

    def test_side_selection_rejects_a_p2_controller_param(self):
        self.prepare_side_selection()
        self.lua.execute('''
            environment.side_param.fields.UserIndex = 1
            environment.side_position = "POS_1P"
            local succeeded, message = pcall(adapter.poll_entry, adapter, adapter:begin_entry())
            assert(not succeeded and message:find("P1 controller"))
            assert(#environment.side_actions == 0)
        ''')

    def test_side_selection_cancel_or_timeout_prevents_confirmation_after_navigation(self):
        for stop_reason in ("cancel", "timeout"):
            with self.subTest(stop_reason=stop_reason):
                self.setUp()
                self.prepare_side_selection()
                self.lua.globals().stop_reason = stop_reason
                self.lua.execute('''
                    local state = adapter:begin_entry()
                    adapter:poll_entry(state)
                    environment.side_position = "POS_1P"
                    if stop_reason == "cancel" then
                        adapter:cancel_entry(state)
                    else
                        environment.now = environment.now + 180
                    end

                    assert(adapter:poll_entry(state).status == "unknown")
                    assert(#environment.side_actions == 1 and environment.side_actions[1] == "InputLeft")
                ''')

    def test_stage_selection_ignores_title_handle_and_finds_the_stage_in_either_order(self):
        for stage_first in (False, True):
            with self.subTest(stage_first=stage_first):
                self.setUp()
                self.prepare_stage_selection()
                self.lua.globals().stage_first = stage_first
                self.lua.execute('''
                    if stage_first then
                        local items = environment.handles.fields._items
                        items[0], items[1] = items[1], items[0]
                    end

                    local state = adapter:begin_entry()
                    local update = adapter:poll_entry(state)
                    adapter:poll_entry(state)
                    assert(environment.stage_confirms == 1 and environment.stage_reads == 1)
                    local event = update.result.events[#update.result.events]
                    assert(event.action == "stage.InputDecide" and event.stage_id == 23)
                    assert(#environment.native_calls == 0)
                ''')

    def test_stage_selection_waits_for_matching_flow_state_activity_and_input(self):
        self.prepare_stage_selection()
        self.lua.execute('''
            local state = adapter:begin_entry()
            local main_flow = environment.stage_work.fields.MainFlow
            environment.stage_work.fields.MainFlow = object("mock.OtherMainFlow")
            adapter:poll_entry(state)
            environment.stage_work.fields.MainFlow = main_flow
            environment.stage_element.fields._Curt = object("app.menu.UIFlowStageSelect.Enter")
            adapter:poll_entry(state)
            environment.stage_element.fields._Curt = environment.stage_show_state
            environment.stage_param.fields.IsActive = false
            adapter:poll_entry(state)
            environment.stage_param.fields.IsActive = true
            environment.stage_input_enabled = false
            adapter:poll_entry(state)
            assert(environment.stage_confirms == 0 and environment.stage_reads == 0)
            environment.stage_input_enabled = true
            adapter:poll_entry(state)
            assert(environment.stage_confirms == 1 and environment.stage_reads == 1)
        ''')

    def test_stage_duplicate_handles_do_not_confirm_twice_in_one_poll(self):
        self.prepare_stage_selection()
        self.lua.execute('''
            environment.handles.fields._items[2] = environment.stage_handle
            environment.handles.fields._size = 3
            adapter:poll_entry(adapter:begin_entry())
            assert(environment.stage_confirms == 1 and environment.stage_reads == 1)
        ''')

    def test_stage_selection_cancel_or_timeout_prevents_confirmation(self):
        for stop_reason in ("cancel", "timeout"):
            with self.subTest(stop_reason=stop_reason):
                self.setUp()
                self.prepare_stage_selection()
                self.lua.globals().stop_reason = stop_reason
                self.lua.execute('''
                    local state = adapter:begin_entry()
                    if stop_reason == "cancel" then
                        adapter:cancel_entry(state)
                    else
                        environment.now = environment.now + 180
                    end

                    assert(adapter:poll_entry(state).status == "unknown")
                    assert(environment.stage_confirms == 0 and environment.stage_reads == 0)
                ''')

    def test_fighters_are_confirmed_on_separate_polls_without_changing_their_selection(self):
        self.prepare_fighter_selection()
        self.lua.execute('''
            local state = adapter:begin_entry()
            adapter:poll_entry(state)
            assert(environment.fighter_confirms[0] == 1 and environment.fighter_confirms[1] == 0)
            adapter:poll_entry(state)
            adapter:poll_entry(state)
            assert(environment.fighter_confirms[0] == 1 and environment.fighter_confirms[1] == 1)
            assert(environment.fighter_ids[0] == 32 and environment.fighter_ids[1] == 1)
            local first, second = state.events[#state.events - 1], state.events[#state.events]
            assert(first.action == "fighter.InputDecide" and first.player_index == 0 and first.fighter_id == 32)
            assert(second.action == "fighter.InputDecide" and second.player_index == 0 and second.fighter_id == 1)
            assert(first.team_id == 0 and second.team_id == 1)
            assert(#environment.native_calls == 0)
        ''')

    def test_fighter_confirmation_waits_for_visible_selection_and_enabled_input(self):
        self.prepare_fighter_selection()
        self.lua.execute('''
            local state = adapter:begin_entry()
            environment.fighter_elements[0].fields._Curt = environment.fighter_hidden_state
            environment.fighter_elements[1].fields._Curt = environment.fighter_hidden_state
            adapter:poll_entry(state)
            environment.fighter_elements[0].fields._Curt = environment.fighter_select_state
            environment.fighter_input_enabled[0] = false
            adapter:poll_entry(state)
            assert(environment.fighter_confirms[0] == 0 and environment.fighter_confirms[1] == 0)
            environment.fighter_input_enabled[0] = true
            adapter:poll_entry(state)
            assert(environment.fighter_confirms[0] == 1 and environment.fighter_confirms[1] == 0)
            environment.fighter_elements[1].fields._Curt = environment.fighter_select_state
            adapter:poll_entry(state)
            assert(environment.fighter_confirms[0] == 1 and environment.fighter_confirms[1] == 1)
        ''')

    def test_fighter_settings_confirm_once_per_team_and_preserve_all_selected_values(self):
        self.prepare_fighter_settings()
        self.lua.execute('''
            local state = adapter:begin_entry()
            adapter:poll_entry(state)
            assert(environment.setting_confirms[0] == 1 and environment.setting_confirms[1] == 0)
            adapter:poll_entry(state)
            adapter:poll_entry(state)
            assert(environment.setting_confirms[0] == 1 and environment.setting_confirms[1] == 1)
            for team_id = 0, 1 do
                local event = state.events[#state.events - 1 + team_id]
                local fields = environment.setting_params[team_id].fields
                assert(event.action == "fighter_settings.InputDecide" and event.team_id == team_id)
                assert(event.fighter_id == environment.fighter_ids[team_id])
                assert(event.color == nil and event.costume == nil)
                assert(fields._FighterId == environment.fighter_ids[team_id])
                assert(fields["<_cacheColorId>k__BackingField"] == 5 + team_id)
                assert(fields["<_cacheCostumeId>k__BackingField"] == 2)
                assert(fields.mPlayerIndex == 0 and fields.mTeamId == team_id)
            end

            assert(#environment.native_calls == 0)
        ''')

    def test_fighter_settings_wait_for_active_panel_and_enabled_input(self):
        self.prepare_fighter_settings()
        self.lua.execute('''
            local state = adapter:begin_entry()
            environment.setting_params[0].fields.mIsActive = false
            environment.setting_params[1].fields.mIsActive = false
            adapter:poll_entry(state)
            environment.setting_params[0].fields.mIsActive = true
            environment.setting_input_enabled[0] = false
            adapter:poll_entry(state)
            assert(environment.setting_confirms[0] == 0 and environment.setting_confirms[1] == 0)
            environment.setting_input_enabled[0] = true
            adapter:poll_entry(state)
            assert(environment.setting_confirms[0] == 1 and environment.setting_confirms[1] == 0)
            environment.setting_params[1].fields.mIsActive = true
            adapter:poll_entry(state)
            assert(environment.setting_confirms[0] == 1 and environment.setting_confirms[1] == 1)
        ''')

    def test_training_completion_requires_consistent_native_configuration(self):
        self.lua.execute('''
            environment.context.offline_training = true
            local state = adapter:begin_entry()
            assert(adapter:poll_entry(state).status == "running")
            local update = adapter:poll_entry(state)
            assert(update.status == "completed" and update.result.stage == "training_ready")
            assert(environment.setup_checks > 0)
            assert(#environment.native_calls == 0)
        ''')

    def test_inconsistent_native_configuration_cannot_be_reported_complete(self):
        self.lua.execute('''
            environment.context.offline_training = true
            environment.setup_error = "menu and battle descriptors disagree"
            local state = adapter:begin_entry()
            for _ = 1, 3 do
                local succeeded, update = pcall(adapter.poll_entry, adapter, state)
                assert(not succeeded or update.status ~= "completed")
            end

            assert(environment.setup_checks > 0 and #environment.native_calls == 0)
        ''')

    def test_readiness_must_remain_consecutive_across_polls(self):
        self.lua.execute('''
            local state = adapter:begin_entry()
            environment.context.offline_training = true
            assert(adapter:poll_entry(state).status == "running")
            environment.context.offline_training = false
            assert(adapter:poll_entry(state).status == "running")
            environment.context.offline_training = true
            assert(adapter:poll_entry(state).status == "running")
            assert(adapter:poll_entry(state).status == "completed")
            assert(environment.setup_checks > 0 and #environment.native_calls == 0)
        ''')


if __name__ == "__main__":
    unittest.main()
