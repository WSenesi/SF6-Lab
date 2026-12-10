-- Startup observation and finite navigation. No operating-system input is sent.
-- UIFlowManager access follows SF6 Replay Bot (MIT); see THIRD_PARTY_NOTICES.md.

---@param GameAdapter table
return function(GameAdapter)
    ---@param object any
    ---@param field_name string
    ---@return any
    local function read_field(object, field_name)
        if not object then
            return nil
        end

        return object:get_field(field_name)
    end

    ---@param object any
    ---@return string?
    local function type_name(object)
        if object then
            return object:get_type_definition():get_full_name()
        end
    end

    ---@param enum_type string
    ---@param value_name string
    ---@return integer
    local function enum_value(enum_type, value_name)
        local definition = assert(sdk.find_type_definition(enum_type))
        return definition:get_field(value_name):get_data(nil)
    end

    ---@return table
    local function flow_objects()
        local objects = {}
        objects.manager = sdk.get_managed_singleton("app.bFlowManager")
        objects.work = read_field(objects.manager, "m_flow_work")
        objects.map = read_field(objects.work, "_FlowMap")
        objects.main_flow = read_field(objects.work, "MainFlow")
        objects.phase = read_field(objects.main_flow, "_Phase")
        objects.ui_manager = sdk.get_managed_singleton("app.UIFlowManager")
        local handles = read_field(objects.ui_manager, "_Handles")
        local items = read_field(handles, "_items")
        local count = read_field(handles, "_size") or 0
        objects.ui_flows = {}
        if items then
            for index = 0, math.min(count, 32) - 1 do
                local handle = items[index]
                if handle then
                    objects.ui_flows[#objects.ui_flows + 1] = {
                        handle = handle,
                        param = read_field(handle, "<Param>k__BackingField"),
                        element = read_field(handle, "<Element>k__BackingField"),
                    }
                end
            end
        end

        return objects
    end

    ---@return table
    function GameAdapter:flow_status()
        local objects = flow_objects()
        local flows = {}
        for _, entry in ipairs(objects.ui_flows) do
            flows[#flows + 1] = type_name(entry.param) or "unavailable"
        end

        local context = self:context()
        return {
            flow_map = type_name(objects.map),
            main_flow = type_name(objects.main_flow),
            scene_id = read_field(objects.work, "_SceneId"),
            transitioning = read_field(objects.work, "IsTransitioning"),
            ui_flows = flows,
            top_ui = flows[1],
            ui_state = objects.ui_flows[1]
                and type_name(read_field(objects.ui_flows[1].element, "_Curt")),
            training = context,
        }
    end

    ---@param value any
    ---@return any
    local function describe_value(value)
        if value == nil then
            return { absent = true }
        end

        if type(value) == "number" or type(value) == "boolean" or type(value) == "string" then
            return value
        end

        return tostring(value)
    end

    ---@param output table
    ---@param definition any
    local function describe_type(output, definition)
        while definition do
            local name = definition:get_full_name()
            if output[name] then
                return
            end

            local description = {
                fields = {},
                methods = {},
            }
            output[name] = description
            for _, field in ipairs(definition:get_fields()) do
                local item = {
                    name = field:get_name(),
                    type = field:get_type():get_full_name(),
                    static = field:is_static(),
                }
                local parent = definition:get_parent_type()
                if item.static and parent and parent:get_full_name() == "System.Enum" then
                    item.value = describe_value(field:get_data(nil))
                end

                description.fields[#description.fields + 1] = item
                local field_type = field:get_type()
                local field_parent = field_type:get_parent_type()
                if field_parent and field_parent:get_full_name() == "System.Enum" then
                    describe_type(output, field_type)
                end
            end

            for _, method in ipairs(definition:get_methods()) do
                local parameters = {}
                local names = method:get_param_names()
                for index, parameter_type in ipairs(method:get_param_types()) do
                    parameters[#parameters + 1] = {
                        name = names[index],
                        type = parameter_type:get_full_name(),
                    }
                end

                description.methods[#description.methods + 1] = {
                    name = method:get_name(),
                    parameters = parameters,
                    returns = method:get_return_type():get_full_name(),
                    static = method:is_static(),
                }
            end

            definition = definition:get_parent_type()
        end
    end

    ---@param report table
    ---@param name string
    ---@param object any
    local function describe_object(report, name, object)
        if not object then
            return
        end

        local definition = object:get_type_definition()
        local description = {
            type = definition:get_full_name(),
            fields = {},
        }
        report.objects[name] = description
        describe_type(report.types, definition)
        while definition do
            for _, field in ipairs(definition:get_fields()) do
                if not field:is_static() then
                    local succeeded, value = pcall(field.get_data, field, object)
                    local field_name = definition:get_full_name() .. "." .. field:get_name()
                    if succeeded then
                        description.fields[field_name] = describe_value(value)
                    else
                        description.fields[field_name] = { error = tostring(value) }
                    end
                end
            end

            definition = definition:get_parent_type()
        end
    end

    ---@return table
    function GameAdapter:flow_probe()
        local report = {
            status = self:flow_status(),
            objects = {},
            types = {},
        }
        local objects = flow_objects()
        for _, name in ipairs({ "manager", "work", "map", "main_flow", "phase" }) do
            describe_object(report, name, objects[name])
        end

        for index, entry in ipairs(objects.ui_flows) do
            describe_object(report, "ui_handle_" .. index, entry.handle)
            describe_object(report, "ui_param_" .. index, entry.param)
            local flow_agent = read_field(entry.param, "UIAgent")
                or read_field(entry.param, "<Agent>k__BackingField")
            describe_object(report, "ui_agent_" .. index, flow_agent)
            describe_object(report, "ui_state_" .. index, read_field(entry.element, "_Curt"))
            if index == 1 then
                describe_object(report, "ui_element", entry.element)
                describe_object(report, "ui_state", read_field(entry.element, "_Curt"))
                local pad_icons = read_field(entry.param, "ArrPadIcon")
                if pad_icons then
                    describe_object(report, "side_pad", pad_icons[0])
                end

                local simple_list = read_field(entry.param, "SimpleList")
                describe_object(report, "simple_list", simple_list)
                if simple_list then
                    report.selection_index = simple_list:call("get_SelectedIndex")
                    local selection_items = simple_list:call("get_Items")
                    report.selection_names = {}
                    for item_index, item in pairs(selection_items) do
                        if item then
                            report.selection_names[tostring(item_index)] = item:call("get_Name")
                            describe_object(report, "selection_item_" .. item_index, item)
                        end
                    end
                end

                local agent = read_field(entry.param, "UIAgent")
                    or read_field(entry.param, "<Agent>k__BackingField")
                local bindings = read_field(agent, "_InputBindings")
                describe_object(report, "ui_agent", agent)
                describe_object(report, "input_delegates", read_field(agent, "<InputDelegates>k__BackingField"))
                describe_object(report, "input_bindings", bindings)
                describe_object(report, "digital_bindings", read_field(bindings, "Digital"))
            end
        end

        for _, name in ipairs({
            "app.menu.UIFlowTitle",
            "app.bBootFlow",
            "app.UIFlowModeSelectHit",
            "app.menu.UIFlowFGMainMenuList.Param",
            "app.UIStartMenu.FlowParam",
            "app.UIStartMenu.StartupType",
            "app.esports.EFGModeCategory",
            "app.esports.EFGModeType",
            "app.menu.ModeTypeData",
            "app.UIPartsSimpleList",
            "app.ModeSelectTimelineCtrl",
            "app.UIFlowSideSelect.Param.PadPosType",
            "app.menu.SelectedFighterCtrl",
            "app.UIFlowTrainingTop",
            "app.UIFlowTrainingMenu",
            "app.UIAgent",
            "app.UIFlowManager",
            "app.InputDigitalFlag",
            "app.training.TrainingManager",
        }) do
            describe_type(report.types, sdk.find_type_definition(name))
        end

        report.input_type_icons = self:read_input_type_icons()

        return report
    end

    ---@class SF6Lab.EntryNavigation
    ---@field started_at integer
    ---@field events table[]
    ---@field cancelled boolean
    ---@field ready_ticks integer
    ---@field stage string?
    ---@field title_decided boolean?
    ---@field mailbox_cancelled boolean?
    ---@field mode_selected boolean?
    ---@field mode_decided boolean?
    ---@field training_decided boolean?
    ---@field last_menu_selection string?
    ---@field menu_selections table<string, boolean>?
    ---@field side_decided boolean?
    ---@field last_side_position string?
    ---@field stage_decided boolean?
    ---@field fighters_decided table<integer, boolean>
    ---@field fighter_settings_decided table<integer, boolean>
    ---@field last_result table?

    ---@return SF6Lab.EntryNavigation
    function GameAdapter:begin_entry()
        return {
            started_at = os.time(),
            events = {},
            cancelled = false,
            ready_ticks = 0,
            fighters_decided = {},
            fighter_settings_decided = {},
        }
    end

    ---@param state SF6Lab.EntryNavigation
    function GameAdapter:cancel_entry(state)
        state.cancelled = true
    end

    ---@param state SF6Lab.EntryNavigation
    ---@return SF6Lab.EntryUpdate
    function GameAdapter:poll_entry(state)
        local flow_snapshot = self:flow_status()
        local stage = flow_snapshot.training.offline_training and "training_ready"
            or flow_snapshot.top_ui or flow_snapshot.flow_map or "waiting_for_game"
        if stage ~= state.stage then
            state.stage = stage
            state.events[#state.events + 1] = {
                elapsed_seconds = os.time() - state.started_at,
                stage = stage,
            }
        end

        local result = {
            stage = stage,
            last_snapshot = flow_snapshot,
            events = state.events,
            elapsed_seconds = os.time() - state.started_at,
        }
        state.last_result = result
        if state.cancelled then
            return {
                status = "unknown",
                result = result,
                error = "entry_cancelled",
            }
        end

        if flow_snapshot.training.error == "online mode"
            or flow_snapshot.training.error == "network mode incompatible with offline training" then
            self:cancel_entry(state)
            return {
                status = "failed",
                result = result,
                error = "entry_unsupported_battle_mode",
            }
        end

        if flow_snapshot.training.offline_training then
            local plan = self:prepare_setup({})
            result.players = plan.before.players
            state.ready_ticks = state.ready_ticks + 1
            if state.ready_ticks >= 2 then
                return { status = "completed", result = result }
            end
        else
            state.ready_ticks = 0
        end

        if result.elapsed_seconds >= 180 then
            self:cancel_entry(state)
            return {
                status = "unknown",
                result = result,
                error = "entry_timeout",
            }
        end

        if flow_snapshot.ui_state == "app.menu.UIFlowTitle.FlowMain.Wait" and not state.title_decided then
            state.title_decided = true
            local entry = flow_objects().ui_flows[1]
            state.events[#state.events + 1] = {
                action = "title.EventDecide",
                skip_pad_check = false,
                elapsed_seconds = result.elapsed_seconds,
            }
            read_field(entry.element, "_Curt"):call("EventDecide", false)
        end

        if flow_snapshot.main_flow == "app.menu.ModeSelectMain"
            and flow_snapshot.top_ui == "app.UIFlowMailBox.UIFlowParam"
            and flow_snapshot.ui_state == "app.UIFlowMailBox.UIFlowMailList"
            and not state.mailbox_cancelled then
            local entry = flow_objects().ui_flows[1]
            local agent = read_field(entry.param, "<Agent>k__BackingField")
            local delegates = read_field(agent, "<InputDelegates>k__BackingField")
            if type_name(delegates) == "app.UIFlowMailBox.UIFlowMailList.InputDelegates"
                and agent:call("get_IsEnableInput") then
                state.mailbox_cancelled = true
                state.events[#state.events + 1] = {
                    action = "mailbox.EventCancel",
                    elapsed_seconds = result.elapsed_seconds,
                }
                delegates:call("EventCancel")
            end
        end

        if flow_snapshot.ui_state == "app.UIFlowModeSelectHit.Wait" and not state.mode_decided then
            local objects = flow_objects()
            local entry = objects.ui_flows[1]
            local simple_list = read_field(entry.param, "SimpleList")
            local fighting_ground_index = enum_value("app.ModeSelectTimelineCtrl.ModeType", "FG")
            if not state.mode_selected then
                state.mode_selected = true
                state.events[#state.events + 1] = {
                    action = "mode.select_fighting_ground",
                    index = fighting_ground_index,
                    elapsed_seconds = result.elapsed_seconds,
                }
                assert(simple_list:call("CanSelect(System.Int32)", fighting_ground_index), "Fighting Ground unavailable")
                simple_list:call("set_SelectedIndex", fighting_ground_index)
            elseif simple_list:call("get_SelectedIndex") == fighting_ground_index
                and objects.main_flow:call("get_IsDecideInputWait") then
                state.mode_decided = true
                state.events[#state.events + 1] = {
                    action = "mode.EventDecide",
                    elapsed_seconds = result.elapsed_seconds,
                }
                read_field(entry.element, "_Curt"):call("EventDecide")
            end
        end

        if flow_snapshot.ui_state == "app.menu.UIFlowFGMainMenuList.Main" and not state.training_decided then
            local entry = flow_objects().ui_flows[1]
            local agent = read_field(entry.param, "UIAgent")
                or read_field(entry.param, "<Agent>k__BackingField")
            if agent:call("get_IsEnableInput") then
                local training_mode = enum_value("app.esports.EFGModeType", "Training")
                local practice_category = enum_value("app.esports.EFGModeCategory", "Practice")
                local selected_category = read_field(entry.param, "modeSelect")
                local selected_mode_data = entry.param:call("GetSelectData")
                local selected_mode_type = read_field(selected_mode_data, "ModeType")
                local selection = tostring(selected_category) .. ":" .. tostring(selected_mode_type)
                if selection == state.last_menu_selection then
                    return { status = "running", result = result }
                end

                state.menu_selections = state.menu_selections or {}
                assert(not state.menu_selections[selection], "Training not found in menu traversal")
                local action
                if selected_category ~= practice_category then
                    action = selected_category > practice_category and "InputTabBack" or "InputTabNext"
                elseif selected_mode_type == training_mode then
                    assert(read_field(selected_mode_data, "Enable"), "Training menu entry is disabled")
                    action = "InputDecide"
                    state.training_decided = true
                else
                    action = "InputDown"
                end

                state.last_menu_selection = selection
                state.menu_selections[selection] = true
                state.events[#state.events + 1] = {
                    action = "menu." .. action,
                    category = selected_category,
                    selected_mode = selected_mode_type,
                    elapsed_seconds = result.elapsed_seconds,
                }
                agent:call(action, enum_value("app.InputDigitalFlag", "Trigger"))
            end
        end

        if flow_snapshot.ui_state == "app.UIFlowSideSelect.Main" and not state.side_decided then
            local entry = flow_objects().ui_flows[1]
            assert(read_field(entry.param, "UserIndex") == 0, "Expected P1 controller selection")
            local pad_controls = read_field(entry.param, "ArrPadIconCtrl")
            local position = pad_controls[0]:call("get_PlayState")
            if position == "POS_1P" then
                state.side_decided = true
                state.events[#state.events + 1] = {
                    action = "side.EventDecide",
                    position = position,
                    elapsed_seconds = result.elapsed_seconds,
                }
                read_field(entry.element, "_Curt"):call("EventDecide")
            elseif (position == "DEFAULT" or position == "POS_2P") and position ~= state.last_side_position then
                state.last_side_position = position
                state.events[#state.events + 1] = {
                    action = "side.InputLeft",
                    position = position,
                    elapsed_seconds = result.elapsed_seconds,
                }
                read_field(entry.param, "UIAgent"):call("InputLeft", enum_value("app.InputDigitalFlag", "Trigger"))
            end
        end

        if flow_snapshot.main_flow == "app.battle.bBattleStageSelectFlow" and not state.stage_decided then
            for _, entry in ipairs(flow_objects().ui_flows) do
                if type_name(entry.param) == "app.menu.UIFlowStageSelect.Param"
                    and type_name(read_field(entry.element, "_Curt")) == "app.menu.UIFlowStageSelect.Show"
                    and read_field(entry.param, "IsActive") then
                    local agent = read_field(entry.param, "<Agent>k__BackingField")
                    if agent:call("get_IsEnableInput") then
                        state.stage_decided = true
                        state.events[#state.events + 1] = {
                            action = "stage.InputDecide",
                            stage_id = entry.param:call("get_SelectedStageId"),
                            elapsed_seconds = result.elapsed_seconds,
                        }
                        agent:call("InputDecide", enum_value("app.InputDigitalFlag", "Trigger"))
                        break
                    end
                end
            end
        end

        if flow_snapshot.main_flow == "app.battle.bBattleFighterSelectFlow" then
            self:poll_setup_selection(state)
        end

        return { status = "running", result = result }
    end

    ---@param plan SF6Lab.SetupPlan
    function GameAdapter:open_fighter_selection(plan)
        local objects = flow_objects()
        assert(type_name(objects.map) == "app.battle.TrainingFlowMap"
            and type_name(objects.main_flow) == "app.battle.bBattleFlow", "offline training battle required")
        local manager = self:manager()
        local selection = self:training_function("app.training.tf_SelectMenu")
        local menu = manager:call("get_MenuFunc")
        if plan.desired[2].control_type ~= plan.before.players[2].menu.control_type then
            menu:call("ChangeControlType", 1, plan.desired[2].control_type, false)
        end
        menu:call("CharacterSelect")
        selection:call("bApply")
    end

    ---@param state SF6Lab.EntryNavigation
    ---@param desired table? Preserved and requested player settings for an in-training selection.
    function GameAdapter:poll_setup_selection(state, desired)
        local objects = flow_objects()
        if desired then
            if objects.map and type_name(objects.map) ~= "app.battle.TrainingFlowMap" then
                error("left offline training during fighter selection", 0)
            end

            local stage = type_name(objects.main_flow) or "transition"
            if stage ~= state.stage then
                state.stage = stage
                state.events[#state.events + 1] = {
                    stage = stage,
                    elapsed_seconds = os.time() - state.started_at,
                }
            end
        end

        if type_name(objects.main_flow) == "app.battle.bBattleFighterSelectFlow" then
            for _, entry in ipairs(objects.ui_flows) do
                if type_name(read_field(entry.element, "_Curt")) == "app.UIFlowUI10501.PlayerParam.Select" then
                    local team_id = entry.param:call("get_TeamId")
                    local player_index = entry.param:call("get_PlayerIndex")
                    local agent = read_field(entry.param, "<Agent>k__BackingField")
                    if not state.fighters_decided[team_id] and agent:call("get_IsEnableInput") then
                        local target = desired and desired[team_id + 1]
                        if target and entry.param:call("get_FighterId") ~= target.character_id then
                            local parent = entry.param:call("get_ParentParam")
                            local cursor = parent:call("FighterIdToCursorId", target.character_id)
                            entry.param:call("set_CursorId", cursor)
                            assert(entry.param:call("get_FighterId") == target.character_id, "fighter cursor mismatch")
                        end

                        state.fighters_decided[team_id] = true
                        state.events[#state.events + 1] = {
                            action = "fighter.InputDecide",
                            team_id = team_id,
                            player_index = player_index,
                            fighter_id = entry.param:call("get_FighterId"),
                            elapsed_seconds = os.time() - state.started_at,
                        }
                        agent:call("InputDecide", enum_value("app.InputDigitalFlag", "Trigger"))
                        break
                    end
                elseif type_name(read_field(entry.element, "_Curt")) == "app.UIFlowUI10505.CharaSetting"
                    and read_field(entry.param, "mIsActive") then
                    local team_id = read_field(entry.param, "mTeamId")
                    local agent = read_field(entry.param, "<Agent>k__BackingField")
                    if not state.fighter_settings_decided[team_id] and agent:call("get_IsEnableInput") then
                        local target = desired and desired[team_id + 1]
                        if target then
                            assert(read_field(entry.param, "_FighterId") == target.character_id, "fighter settings mismatch")
                            if entry.param:call("GetCostumeId") ~= target.costume_id then
                                local option = entry.param:call("GetCostumeIndex", target.costume_id)
                                assert(option >= 0, "costume option unavailable")
                                entry.param:call("setCostume", option)
                            end

                            if entry.param:call("GetColorId") ~= target.color_id then
                                local option = entry.param:call("GetColorIndex", target.color_id)
                                assert(option >= 0, "color option unavailable")
                                entry.param:call("setColor", option)
                            end
                            assert(entry.param:call("GetCostumeId") == target.costume_id
                                and entry.param:call("GetColorId") == target.color_id, "appearance selection mismatch")
                        end

                        state.fighter_settings_decided[team_id] = true
                        state.events[#state.events + 1] = {
                            action = "fighter_settings.InputDecide",
                            team_id = team_id,
                            fighter_id = read_field(entry.param, "_FighterId"),
                            elapsed_seconds = os.time() - state.started_at,
                        }
                        agent:call("InputDecide", enum_value("app.InputDigitalFlag", "Trigger"))
                        break
                    end
                end
            end
        end
    end
end
