-- Native training access adapted from SF6_Tools (MIT), copyright 2026 Wael Hadjmouldi.
-- See SF6_TOOLS_LICENSE.txt. No upstream module is loaded or auto-executed.

---@param GameAdapter SF6Lab.GameAdapter
---@param adapter_helpers SF6Lab.GameAdapterHelpers
return function(GameAdapter, adapter_helpers)
    local require_value = adapter_helpers.need
    local as_number = adapter_helpers.number
    local require_boolean = adapter_helpers.boolean
    local get_enum_names = adapter_helpers.enums
    local get_object_address = adapter_helpers.address


    -- Native recording objects and allocated input buffers.

    ---@return REFramework.ManagedObject
    function GameAdapter:record()
        return require_value(self:manager():call("get_RecordFunc"), "native RecordFunc unavailable")
    end

    ---@return number
    function GameAdapter:record_state()
        return require_value(
            as_number(require_value(self:record():get_field("_gData")):get_field("State")),
            "record state unavailable"
        )
    end

    ---@return boolean
    function GameAdapter:playback_idle()
        -- Upstream TrainingReactions reads _gData.State: 0=Stop, 5=Play.
        return not self.playback and self:record_state() == 0
    end

    ---@return REFramework.ManagedObject
    function GameAdapter:slots()
        local character_id = require_value(self.character_ids[2], "P2 character ID unavailable")
        local fighter_data = self:record():get_field("_tData"):get_field("RecordSetting"):get_field("FighterDataList")
        return require_value(fighter_data:call("get_Item", character_id), "P2 recording data unavailable"):get_field("RecordSlots")
    end

    ---@param slot_index integer
    ---@return REFramework.ManagedObject recording_slot
    ---@return REFramework.ManagedObject input_data
    ---@return REFramework.ManagedObject? input_buffer
    function GameAdapter:slot(slot_index)
        local recording_slot = require_value(self:slots():call("get_Item", slot_index), "native slot unavailable")
        local input_data = require_value(recording_slot:get_field("InputData"), "slot InputData unavailable")
        return recording_slot, input_data, input_data:get_field("buff")
    end

    ---@param slot_index integer
    ---@return SF6Lab.SlotSnapshot
    function GameAdapter:export_slot(slot_index)
        local recording_slot, input_data, input_buffer = self:slot(slot_index)
        local capacity = input_buffer and as_number(input_buffer:call("get_Length")) or 0
        local frame_count = require_value(as_number(recording_slot:get_field("Frame")), "slot frame count unavailable")
        if frame_count < 0 or frame_count > 3600 or frame_count > capacity then
            error("invalid or oversized native slot", 0)
        end

        local inputs = {}
        for input_index = 0, frame_count - 1 do
            ---@cast input_buffer REFramework.ManagedObject
            local input_value = input_buffer:call("GetValue", input_index)
            inputs[#inputs + 1] = require_value(
                type(input_value) == "number" and input_value or as_number(input_value:get_field("mValue")),
                "slot input unreadable"
            )
        end

        return {
            slot = slot_index,
            character_id = self.character_ids[2],
            capacity = capacity,
            frame = frame_count,
            num = require_value(as_number(input_data:get_field("Num")), "slot Num unavailable"),
            inputs = inputs,
            valid = require_boolean(recording_slot:get_field("IsValid"), "IsValid"),
            active = require_boolean(recording_slot:get_field("IsActive"), "IsActive"),
            weight = require_value(as_number(recording_slot:get_field("Weight")), "slot Weight unavailable"),
        }
    end

    ---@param slot_index integer
    ---@param inputs integer[]
    function GameAdapter:import_slot(slot_index, inputs)
        local recording_slot, input_data, input_buffer = self:slot(slot_index)
        if not input_buffer or input_buffer:call("get_Length") < #inputs then
            error("slot capacity insufficient", 0)
        end

        for input_index, input_value in ipairs(inputs) do
            input_buffer:call("SetValue", sdk.create_uint16(input_value), input_index - 1)
        end

        recording_slot:set_field("Frame", #inputs)
        input_data:set_field("Num", #inputs)
        recording_slot:set_field("IsValid", true)
        -- Activation and weighting belong to playback, never implicitly change them here.
    end

    ---@param slot_index integer
    ---@param prior_slot SF6Lab.SlotSnapshot
    function GameAdapter:restore_slot(slot_index, prior_slot)
        self:import_slot(slot_index, prior_slot.inputs)
        local recording_slot, input_data = self:slot(slot_index)
        recording_slot:set_field("Frame", prior_slot.frame)
        input_data:set_field("Num", prior_slot.num)
        recording_slot:set_field("IsValid", prior_slot.valid)
        recording_slot:set_field("IsActive", prior_slot.active)
        recording_slot:set_field("Weight", prior_slot.weight)
    end


    -- Playback owns only the activation and weights it saved for the current context.

    ---@param slot_index integer
    ---@return { record_state_before: integer, slots: SF6Lab.PlaybackSlotState[], selected_slot: integer }
    function GameAdapter:start_playback(slot_index)
        if not self:playback_idle() then
            error("native playback is not idle", 0)
        end

        local selected_slot = self:export_slot(slot_index)
        if not selected_slot.valid or selected_slot.frame < 1 then
            error("selected slot is empty", 0)
        end

        local recording_slots = self:slots()
        local record_function = self:record()
        local saved_slot_states = {}
        for current_index = 0, 7 do
            local recording_slot = require_value(recording_slots:call("get_Item", current_index))
            saved_slot_states[current_index + 1] = {
                slot = current_index,
                active = require_boolean(recording_slot:get_field("IsActive"), "IsActive"),
                weight = as_number(recording_slot:get_field("Weight")),
            }
            require_value(saved_slot_states[current_index + 1].weight, "slot weight unavailable")
        end

        -- Save ownership before the first mutation, so partial setup can be rolled back.
        self.playback = {
            token = self:context().token,
            record_address = get_object_address(record_function),
            slots = saved_slot_states,
        }
        for current_index = 0, 7 do
            local recording_slot = recording_slots:call("get_Item", current_index)
            recording_slot:set_field("IsActive", current_index == slot_index)
            recording_slot:set_field("Weight", current_index == slot_index and 1 or 0)
        end

        record_function:call("SetPlay", true)
        record_function:call("ForceApply")
        return {
            record_state_before = 0,
            slots = saved_slot_states,
            selected_slot = slot_index,
        }
    end

    function GameAdapter:stop_playback()
        local owned_playback = self.playback
        if not owned_playback then
            return
        end

        local context = self:context()
        if not context.offline_training or context.token ~= owned_playback.token then
            self.playback = nil
            error("playback context changed; detached without writing stale objects; native stop/restoration unconfirmed", 0)
        end

        local record_function = self:record()
        if get_object_address(record_function) ~= owned_playback.record_address then
            self.playback = nil
            error("record object changed; native restoration unconfirmed", 0)
        end

        record_function:call("SetPlay", false)
        local recording_slots = self:slots()
        for _, prior_slot in ipairs(owned_playback.slots) do
            local recording_slot = recording_slots:call("get_Item", prior_slot.slot)
            recording_slot:set_field("IsActive", prior_slot.active)
            recording_slot:set_field("Weight", prior_slot.weight)
        end

        self.playback = nil
    end


    -- Guard settings use enum values discovered from the current game build.

    ---@return REFramework.ManagedObject
    function GameAdapter:guard_data()
        return self:manager():get_field("_tData"):get_field("GuardSetting"):get_field("DummyData")
    end

    ---@return number
    function GameAdapter:get_guard()
        return require_value(as_number(self:guard_data():get_field("GuardType")), "GuardType unavailable")
    end

    ---@return table<number, string>
    function GameAdapter:guard_values()
        return get_enum_names(self:guard_data(), "GuardType")
    end

    ---@param type_name string
    ---@return REFramework.ManagedObject
    function GameAdapter:training_function(type_name)
        local function_entries = self:manager():get_field("_tfFuncs"):get_field("_entries")
        for entry_index = 0, function_entries:call("get_Length") - 1 do
            local candidate = function_entries[entry_index]:get_field("value")
            if candidate and candidate:get_type_definition():get_full_name() == type_name then
                return candidate
            end
        end

        error(type_name .. " unavailable", 0)
    end

    ---@param guard_value integer
    function GameAdapter:set_guard(guard_value)
        if self:guard_values()[guard_value] == nil then
            error("GuardType enum value unavailable", 0)
        end

        local guard_function = self:training_function("app.training.tf_GuardSetting")
        require_value(guard_function:get_type_definition():get_method("bApply"), "guard bApply unavailable")
        self:guard_data():set_field("GuardType", guard_value)
        guard_function:call("bApply")
    end


    -- Native menu requests; completion is established by independent battle readback.

    ---@param parent any
    ---@param name string
    ---@return any
    local function named_child(parent, name)
        local child = parent and parent:call("get_Child")
        while child do
            if child:call("get_Name") == name then
                return child
            end
            child = child:call("get_Next")
        end
    end

    ---@return string[]? Native HUD glyph messages, ordered P1 then P2.
    function GameAdapter:read_input_type_icons()
        local manager = sdk.get_managed_singleton("app.UIAgentManager")
        local entries = manager and manager:get_field("_Entries")
        if not entries then
            return nil
        end

        for index = 0, entries:call("get_Count") - 1 do
            local agent = entries:call("get_Item", index):get_field("Agent")
            local object = agent and agent:call("get_GameObject")
            if object and object:call("get_Name") == "BattleHud_InputTypeIcon" then
                local hud = named_child(agent:call("get_ControlMain"), "c_hud")
                local icons = {}
                for side = 0, 1 do
                    local label = named_child(named_child(hud, "p_TypeIcon_" .. side), "e_typeicon")
                    icons[side + 1] = label and label:call("get_Message")
                end
                return icons
            end
        end
    end

    local control_icons = { [0] = "<TYPEICON n>", [1] = "<TYPEICON c>" }

    ---@param icons string[]?
    ---@param desired table
    ---@return boolean
    local function hud_matches(icons, desired)
        return icons ~= nil and icons[1] == control_icons[desired[1].control_type]
            and icons[2] == control_icons[desired[2].control_type]
    end

    local menu_config_fields = {
        character_id = "FighterID",
        control_type = "InputType",
        color_id = "ColorID",
        costume_id = "CosutumeID",
        key_config_preset = "KeyConfigPreset",
        negative_edge = "NegativeEdge",
        low_stick_sensitivity = "LowStickSensitivity",
        manual_pos_x = "ManualPosX",
    }
    local descriptor_fields = {
        character_id = "FighterId",
        control_type = "CommandType",
        color_id = "Color",
        costume_id = "Costume",
        ctrl_type = "CtrlType",
        pad_id = "PadId",
    }

    ---@param object REFramework.ManagedObject
    ---@param fields table<string, string>
    ---@return table<string, number|boolean>
    local function read_setup_fields(object, fields)
        local values = {}
        for name, field_name in pairs(fields) do
            local value = object:get_field(field_name)
            if name == "negative_edge" or name == "low_stick_sensitivity" then
                values[name] = require_boolean(value, field_name)
            else
                values[name] = require_value(as_number(value), "setup " .. field_name .. " unavailable")
            end
        end

        return values
    end

    ---@param adapter SF6Lab.GameAdapter
    ---@return table
    local function read_setup_snapshot(adapter)
        local context = adapter:context()
        local snapshot = {
            offline_training = context.offline_training,
            flags = context.training_state or {},
            players = {},
        }
        if not context.offline_training then
            snapshot.error = context.error or "offline training unavailable"
            return snapshot
        end

        local succeeded, read_error = pcall(function()
            local training_manager = adapter:manager()
            local flow_manager = require_value(sdk.get_managed_singleton("app.bFlowManager"))
            local flow_work = require_value(flow_manager:get_field("m_flow_work"))
            local flow_map = require_value(flow_work:get_field("_FlowMap"))
            local player_data = require_value(training_manager:get_field("_tData"))
                :get_field("SelectMenu"):get_field("PlayerDatas")
            local battle_desc = require_value(training_manager:get_field("_BattleDesc"), "training BattleDesc unavailable")
            local flow_desc = require_value(flow_map:get_field("m_desc"), "flow BattleDesc unavailable")
            for player_index = 1, 2 do
                snapshot.players[player_index] = {
                    menu = read_setup_fields(require_value(player_data[player_index - 1]), menu_config_fields),
                    battle = read_setup_fields(
                        require_value(battle_desc:call("getFighter", player_index - 1, 0)), descriptor_fields
                    ),
                    flow = read_setup_fields(
                        require_value(flow_desc:call("getFighter", player_index - 1, 0)), descriptor_fields
                    ),
                    actual = {
                        character_id = require_value(adapter.character_ids[player_index], "actual character ID unavailable"),
                        control_type = require_value(
                            adapter.actual_control_types[player_index], "actual control type unavailable"
                        ),
                    },
                }
            end
        end)
        if not succeeded then
            snapshot.error = tostring(read_error)
        end

        return snapshot
    end

    ---@param snapshot table
    ---@return boolean
    local function setup_snapshot_ready(snapshot)
        return snapshot.offline_training and snapshot.error == nil
            and snapshot.players[1] ~= nil and snapshot.players[2] ~= nil
    end

    ---@param current table
    ---@param expected table
    ---@return boolean
    local function values_match(current, expected)
        for name, value in pairs(expected) do
            if current[name] ~= value then
                return false
            end
        end

        return true
    end

    ---@param player table
    ---@param desired table
    ---@return boolean
    local function setup_player_matches(player, desired)
        if not values_match(player.menu, desired)
            or player.actual.character_id ~= desired.character_id
            or player.actual.control_type ~= desired.control_type then
            return false
        end

        for _, descriptor in ipairs({ player.battle, player.flow }) do
            for _, name in ipairs({ "character_id", "control_type", "color_id", "costume_id" }) do
                if descriptor[name] ~= desired[name] then
                    return false
                end
            end
        end

        return true
    end

    ---@param values table
    ---@return table
    local function copy_values(values)
        local copied = {}
        for name, value in pairs(values) do
            copied[name] = value
        end

        return copied
    end

    ---@param character_id integer
    local function validate_setup_character(character_id)
        -- The pinned SF6_Tools CHARACTER_NAMES table lists 1-22 and 25-33; 0 is a placeholder.
        if not ((character_id >= 1 and character_id <= 22) or (character_id >= 25 and character_id <= 33)) then
            error("character_id is not in the known ordinary roster", 0)
        end

        local enum_type = require_value(sdk.find_type_definition("app.EPlayerType"), "EPlayerType unavailable")
        local enum_field = enum_type:get_field(string.format("ESF_%03d", character_id))
        if not enum_field or not enum_field:is_static() or as_number(enum_field:get_data(nil)) ~= character_id then
            error("character_id is absent from the current EPlayerType enum", 0)
        end
    end

    ---@param args table<string, any>
    ---@return SF6Lab.SetupPlan
    function GameAdapter:prepare_setup(args)
        if args.character_id ~= nil then
            validate_setup_character(args.character_id)
        end

        local before = read_setup_snapshot(self)
        if not setup_snapshot_ready(before) then
            error(before.error or "training setup is not ready", 0)
        end

        for _, player in ipairs(before.players) do
            if not setup_player_matches(player, player.menu) then
                error("menu, battle descriptors and actual player state disagree", 0)
            end
        end

        local desired = { copy_values(before.players[1].menu), copy_values(before.players[2].menu) }
        if args.character_id ~= nil and args.character_id ~= desired[2].character_id then
            desired[2].color_id = 0
            desired[2].costume_id = 0
        end

        for name, value in pairs(args) do
            desired[2][name] = value
        end

        if next(args) then
            before.hud_input_icons = self:read_input_type_icons()
        end

        return {
            before = before,
            desired = desired,
            requested = copy_values(args),
        }
    end

    ---@param plan SF6Lab.SetupPlan
    function GameAdapter:apply_setup(plan)
        if setup_player_matches(plan.before.players[2], plan.desired[2])
            and hud_matches(plan.before.hud_input_icons, plan.desired) then
            return
        end

        plan.selection = self:begin_entry()
        self:open_fighter_selection(plan)
    end

    ---@param plan SF6Lab.SetupPlan
    ---@return SF6Lab.SetupCheck
    function GameAdapter:check_setup(plan)
        if plan.selection then
            self:poll_setup_selection(plan.selection, plan.desired)
        end

        local snapshot = read_setup_snapshot(self)
        local ready = setup_snapshot_ready(snapshot)
        local p1_preserved = false
        local matched = false
        if ready then
            local player_one = snapshot.players[1]
            local prior_player_one = plan.before.players[1]
            p1_preserved = setup_player_matches(player_one, prior_player_one.menu)
                and values_match(player_one.battle, prior_player_one.battle)
                and values_match(player_one.flow, prior_player_one.flow)
            matched = setup_player_matches(player_one, plan.desired[1])
                and setup_player_matches(snapshot.players[2], plan.desired[2])
            if matched then
                snapshot.hud_input_icons = self:read_input_type_icons()
                matched = hud_matches(snapshot.hud_input_icons, plan.desired)
            end
        end

        return {
            ready = ready,
            matched = matched,
            p1_preserved = p1_preserved,
            snapshot = snapshot,
        }
    end
end
