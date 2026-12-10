-- SF6 SDK access patterns adapted from SF6_Tools (MIT), copyright 2026 Wael Hadjmouldi.
-- See sf6_lab/SF6_TOOLS_LICENSE.txt. Upstream commit is pinned in dependency-lock.json.
-- These bindings require real-game calibration; unknown fields fail closed.

---@class SF6Lab.HookAvailability
---@field battle_hook boolean
---@field input_hook boolean
---@field character_hook boolean

---@class SF6Lab.InputOwnership
---@field address string
---@field token string
---@field mask integer
---@field before_input number
---@field before_switch number

---@class SF6Lab.PlaybackSlotState
---@field slot integer
---@field active boolean
---@field weight number

---@class SF6Lab.PlaybackOwnership
---@field token string
---@field record_address string
---@field slots SF6Lab.PlaybackSlotState[]

---@class SF6Lab.GameAdapterHelpers
---@field need fun(value: any, message?: string): any
---@field number fun(value: any): number?
---@field boolean fun(value: any, field_name: string): boolean
---@field enums fun(managed_object: REFramework.ManagedObject, field_name: string): table<number, string>
---@field address fun(managed_object: REFramework.ManagedObject): string

---@class SF6Lab.GameAdapter : SF6Lab.GamePort
---@field hooks SF6Lab.HookAvailability
---@field character_ids table<integer, number>
---@field actual_control_types table<integer, number>
---@field input_callbacks integer
---@field inputs SF6Lab.PlayerInput[]
---@field playback SF6Lab.PlaybackOwnership?
---@field record fun(self: SF6Lab.GameAdapter): REFramework.ManagedObject
---@field record_state fun(self: SF6Lab.GameAdapter): number
---@field slots fun(self: SF6Lab.GameAdapter): REFramework.ManagedObject
---@field slot fun(self: SF6Lab.GameAdapter, slot_index: integer): REFramework.ManagedObject, REFramework.ManagedObject, REFramework.ManagedObject?
---@field guard_data fun(self: SF6Lab.GameAdapter): REFramework.ManagedObject
---@field training_function fun(self: SF6Lab.GameAdapter, type_name: string): REFramework.ManagedObject
---@field read_input_type_icons fun(self: SF6Lab.GameAdapter): string[]?
---@field open_fighter_selection fun(self: SF6Lab.GameAdapter, plan: SF6Lab.SetupPlan)
---@field poll_setup_selection fun(self: SF6Lab.GameAdapter, state: SF6Lab.EntryNavigation, desired?: table)
local GameAdapter = {}
GameAdapter.__index = GameAdapter


-- SDK values and enum metadata.

---@generic T
---@param value T?
---@param message string?
---@return T
local function require_value(value, message)
    if value == nil then
        error(message or "missing SDK object", 0)
    end

    return value
end

---@param value any Native number or dynamically boxed SDK value.
---@return number?
local function as_number(value)
    if type(value) == "number" then
        return value
    end

    if value == nil then
        return nil
    end

    local succeeded, numeric_value = pcall(function()
        return value:get_field("value__")
    end)
    if succeeded and type(numeric_value) == "number" then
        return numeric_value
    end

    return tonumber(tostring(value))
end

---@param value any SDK booleans may be exposed as a boolean or the number 0/1.
---@param field_name string
---@return boolean
local function require_boolean(value, field_name)
    if value == true or value == 1 then
        return true
    end

    if value == false or value == 0 then
        return false
    end

    error(field_name .. " is not a readable boolean", 0)
end

---@generic T
---@param read_value fun(): T
---@return T?
local function try_read(read_value)
    local succeeded, value = pcall(read_value)
    if succeeded then
        return value
    end
end

---@param managed_object REFramework.ManagedObject
---@return string
local function get_object_address(managed_object)
    return tostring(managed_object:get_address())
end

---@type table<string, table<number, string>>
local enum_names_by_field = {}

---@param managed_object REFramework.ManagedObject
---@param field_name string
---@return table<number, string>
local function get_enum_names(managed_object, field_name)
    local type_definition = managed_object:get_type_definition()
    local cache_key = type_definition:get_full_name() .. "." .. field_name
    if enum_names_by_field[cache_key] then
        return enum_names_by_field[cache_key]
    end

    local enum_field = require_value(type_definition:get_field(field_name), "missing enum field " .. field_name)
    local names_by_value = {}
    for _, value_field in ipairs(enum_field:get_type():get_fields()) do
        if value_field:is_static() then
            local numeric_value = as_number(value_field:get_data(nil))
            if numeric_value ~= nil then
                names_by_value[numeric_value] = value_field:get_name()
            end
        end
    end

    enum_names_by_field[cache_key] = names_by_value
    return names_by_value
end


-- Adapter lifecycle and live training context.

---@return SF6Lab.GameAdapter
function GameAdapter.new()
    return setmetatable({
        hooks = {
            battle_hook = false,
            input_hook = false,
            character_hook = false,
        },
        character_ids = {},
        actual_control_types = {},
        input_callbacks = 0,
        inputs = { { applied = 0 }, { applied = 0 } },
    }, GameAdapter)
end

---@return SF6Lab.Capabilities
function GameAdapter:capabilities()
    return {
        battle_hook = self.hooks.battle_hook,
        input_hook = self.hooks.input_hook,
        character_hook = self.hooks.character_hook,
        control_player = 2,
        shared_sequence = true,
        compatibility = "unverified",
        direction_mapping = "native_left4_right8; rl_dir_true_right",
        guard_values = try_read(function()
            return self:guard_values()
        end),
    }
end

---@return REFramework.ManagedObject player_one
---@return REFramework.ManagedObject player_two
function GameAdapter:players()
    local battle_type = require_value(sdk.find_type_definition("gBattle"), "gBattle unavailable")
    local player_collection = require_value(
        require_value(battle_type:get_field("Player")):get_data(nil),
        "gBattle.Player unavailable"
    )

    return require_value(player_collection.mcPlayer[0], "P1 unavailable"),
        require_value(player_collection.mcPlayer[1], "P2 unavailable")
end

---@return REFramework.ManagedObject
function GameAdapter:manager()
    return require_value(sdk.get_managed_singleton("app.training.TrainingManager"), "TrainingManager unavailable")
end

---@param training_manager REFramework.ManagedObject
---@return boolean
local function has_training_widgets(training_manager)
    local widget_entries = require_value(training_manager:get_field("_ViewUIWigetDict")):get_field("_entries")
    for entry_index = 0, require_value(widget_entries):call("get_Count") - 1 do
        local widgets = widget_entries:call("get_Item", entry_index):get_field("value")
        if widgets then
            for widget_index = 0, widgets:call("get_Count") - 1 do
                local widget = widgets:call("get_Item", widget_index)
                if widget then
                    local type_name = widget:get_type_definition():get_full_name()
                    if type_name:find("Training", 1, true) or type_name:find("TM", 1, true) then
                        return true
                    end
                end
            end
        end
    end

    return false
end

---@return SF6Lab.Context
function GameAdapter:context()
    ---@type SF6Lab.Context
    local context = { offline_training = false }
    local succeeded, context_error = pcall(function()
        local network_manager = require_value(
            sdk.get_managed_singleton("app.network.NetworkManager"),
            "NetworkManager unavailable"
        )
        local network_session = require_value(network_manager:get_field("<Session>k__BackingField"), "network session unavailable")
        local battle_session = require_value(network_session:get_field("<FGBattle>k__BackingField"), "FGBattle unavailable")
        local battle_rule = require_value(battle_session:get_field("<BattleRule>k__BackingField"), "battle rule unavailable")
        local game_mode = require_value(as_number(battle_rule:get_field("GameMode")), "GameMode unreadable")
        context.mode = game_mode

        local mode_names = get_enum_names(battle_rule, "GameMode")
        context.mode_names = mode_names
        context.mode_name = mode_names[game_mode]

        -- The network rule is NONE during offline training on the calibrated build.
        local normalized_mode_name = (context.mode_name or ""):lower():gsub("[^a-z]", "")
        if game_mode >= 14 and game_mode <= 18 then
            error("online mode", 0)
        end

        if normalized_mode_name ~= "none" and normalized_mode_name ~= "training"
            and normalized_mode_name ~= "offlinetraining" then
            error("network mode incompatible with offline training", 0)
        end

        local flow_manager = require_value(sdk.get_managed_singleton("app.bFlowManager"), "FlowManager unavailable")
        local flow_work = require_value(flow_manager:get_field("m_flow_work"), "flow work unavailable")
        local flow_map = require_value(flow_work:get_field("_FlowMap"), "flow map unavailable")
        context.flow_map_type = flow_map:get_type_definition():get_full_name()
        if context.flow_map_type ~= "app.battle.TrainingFlowMap" then
            error("offline training flow not confirmed", 0)
        end

        local training_manager = self:manager()
        context.training_state = {
            transitioning = require_boolean(flow_work:get_field("IsTransitioning"), "IsTransitioning"),
            reloading = require_boolean(flow_map:get_field("IsReloadAsset"), "IsReloadAsset"),
            setup_finished = require_boolean(training_manager:get_field("_IsSetuped"), "_IsSetuped"),
            refresh_requested = require_boolean(training_manager:get_field("_IsReqRefresh"), "_IsReqRefresh"),
        }
        if context.training_state.transitioning then
            error("training transition in progress", 0)
        end

        if context.training_state.reloading then
            error("training asset reload in progress", 0)
        end

        if not context.training_state.setup_finished then
            error("training setup incomplete", 0)
        end

        if context.training_state.refresh_requested then
            error("training refresh in progress", 0)
        end

        local training_data = require_value(training_manager:get_field("_tData"), "training data unavailable")
        require_value(training_data:get_field("SelectMenu"))
        context.control_types = try_read(function()
            local player_data = training_data:get_field("SelectMenu"):get_field("PlayerDatas")
            return {
                require_value(as_number(player_data[0]:get_field("InputType"))),
                require_value(as_number(player_data[1]:get_field("InputType"))),
            }
        end)
        require_value(training_data:get_field("ParameterSetting"))
        require_value(training_data:get_field("GuardSetting"))
        if not has_training_widgets(training_manager) then
            error("native training widgets unavailable", 0)
        end

        local player_one, player_two = self:players()
        context.token = get_object_address(training_manager) .. ":" .. get_object_address(player_one) .. ":"
            .. get_object_address(player_two) .. ":" .. tostring(self.character_ids[1]) .. ":" .. tostring(self.character_ids[2])
        context.character_ids = { self.character_ids[1], self.character_ids[2] }
        context.offline_training = true
        context.pause_bits = try_read(function()
            return sdk.get_managed_singleton("app.PauseManager"):get_field("_CurrentPauseTypeBit")
        end)

        -- Unknown pause state blocks injection rather than treating an absent value as unpaused.
        context.paused = context.pause_bits ~= 64 and context.pause_bits ~= 2112
    end)
    if not succeeded then
        context.error = tostring(context_error)
    end

    return context
end


-- Direct P2 input ownership. Public masks and the native input fields use opposite horizontal bits.

---@param mask integer
---@return integer
local function swap_horizontal(mask)
    return (mask & ~12) | ((mask & 4) << 1) | ((mask & 8) >> 1)
end

---@param mask integer Native pl_input_new mask: left=4, right=8.
---@param rl_dir boolean
---@return SF6Lab.InputDirections
function GameAdapter:input_directions(mask, rl_dir)
    require_value(mask, "input mask unavailable")
    if type(rl_dir) ~= "boolean" then
        error("facing unavailable", 0)
    end

    -- Both facing directions were checked against displacement on build 25071972.
    local absolute_mask = swap_horizontal(mask)
    local relative_mask = absolute_mask
    if not rl_dir then
        relative_mask = swap_horizontal(absolute_mask)
    end

    local numpad_directions = {
        [0] = 5,
        [1] = 8,
        [2] = 2,
        [4] = 6,
        [8] = 4,
        [5] = 9,
        [9] = 7,
        [6] = 3,
        [10] = 1,
    }
    return {
        absolute_mask = absolute_mask,
        relative_mask = relative_mask,
        absolute_direction = numpad_directions[absolute_mask & 15],
        relative_direction = numpad_directions[relative_mask & 15],
        facing_right = rl_dir,
    }
end

---@class SF6Lab.PlayerInput
---@field applied integer
---@field pending_mask integer?
---@field pending_direction_mode SF6Lab.DirectionMode?
---@field initial_facing boolean?
---@field applied_mask integer?
---@field owned_input SF6Lab.InputOwnership?

---@param state SF6Lab.PlayerInput
---@param mask integer?
---@param direction_mode SF6Lab.DirectionMode?
---@param initial_facing boolean?
local function prepare_input(state, mask, direction_mode, initial_facing)
    state.pending_mask = mask
    state.pending_direction_mode = direction_mode or "absolute"
    state.initial_facing = initial_facing
    state.applied = 0
    state.applied_mask = nil
end

---@param mask integer
---@param direction_mode SF6Lab.DirectionMode?
---@param initial_facing boolean?
---@param p1_mask integer?
---@param p1_facing boolean?
function GameAdapter:set_input(mask, direction_mode, initial_facing, p1_mask, p1_facing)
    prepare_input(self.inputs[2], mask, direction_mode, initial_facing)
    prepare_input(self.inputs[1], p1_mask, direction_mode, p1_facing)
end

---@return boolean
function GameAdapter:input_confirmed()
    return self.inputs[2].applied > 0 and (self.inputs[1].pending_mask == nil or self.inputs[1].applied > 0)
end

---@param side integer
---@param context SF6Lab.Context? Reused only within the current input callback.
function GameAdapter:inject_input(side, context)
    local state = self.inputs[side]
    if state.pending_mask == nil then
        return
    end

    context = context or self:context()
    if not context.offline_training or context.paused then
        return
    end

    if not self:playback_idle() then
        error("native playback/recording started during sequence", 0)
    end

    local player = select(side, self:players())
    local before_input = require_value(as_number(player:get_field("pl_input_new")), "player input unavailable")
    local before_switch = require_value(as_number(player:get_field("pl_sw_new")), "player switch input unavailable")
    local applied_mask = state.pending_mask
    ---@cast applied_mask integer
    if state.pending_direction_mode ~= "absolute" then
        local facing = state.initial_facing
        if state.pending_direction_mode == "relative_current" then
            facing = player:get_field("rl_dir")
        end

        if type(facing) ~= "boolean" then
            error("facing unavailable", 0)
        end

        if not facing then
            applied_mask = swap_horizontal(applied_mask)
        end
    end

    applied_mask = swap_horizontal(applied_mask)
    local prior_ownership = state.owned_input
    if prior_ownership and prior_ownership.address == get_object_address(player) and prior_ownership.token == context.token then
        if before_input == prior_ownership.mask then
            before_input = prior_ownership.before_input
        end

        if before_switch == prior_ownership.mask then
            before_switch = prior_ownership.before_switch
        end
    end

    state.owned_input = {
        address = get_object_address(player),
        token = context.token,
        mask = applied_mask,
        before_input = before_input,
        before_switch = before_switch,
    }
    player:set_field("pl_input_new", applied_mask)
    player:set_field("pl_sw_new", applied_mask)
    state.applied = state.applied + 1
    state.applied_mask = applied_mask
end

local function release_side(self, side)
    local state = self.inputs[side]
    state.pending_mask = nil
    state.pending_direction_mode = nil
    state.initial_facing = nil
    state.applied = 0
    state.applied_mask = nil
    local owned_input = state.owned_input
    if not owned_input then
        return
    end

    local context = self:context()
    -- Never dereference a retained managed player after leaving the scene.
    if not context.offline_training or context.token ~= owned_input.token then
        state.owned_input = nil
        return
    end

    local player = select(side, self:players())
    if get_object_address(player) ~= owned_input.address then
        state.owned_input = nil
        return
    end

    -- Leave newer engine/third-party writes alone. Restore only still-owned fields.
    if as_number(player:get_field("pl_input_new")) == owned_input.mask then
        player:set_field("pl_input_new", owned_input.before_input)
    end

    if as_number(player:get_field("pl_sw_new")) == owned_input.mask then
        player:set_field("pl_sw_new", owned_input.before_switch)
    end

    state.owned_input = nil
end


function GameAdapter:release_input()
    local p1_ok, p1_error = pcall(release_side, self, 1)
    release_side(self, 2)
    if not p1_ok then
        error(p1_error, 0)
    end
end


-- Observations preserve dynamically available SDK values without inventing defaults.

local function read_collision_boxes(object)
    local infos = object.mpActParam.Collision.Infos
    local items = infos._items
    local boxes = { count = 0, items = {} }
    for index = 0, infos._size - 1 do
        local rect = items[index]
        if rect then
            local kind = "other"
            if rect:get_field("HitPos") ~= nil then
                if rect.TypeFlag > 0 then
                    kind = "attack"
                elseif rect.GuardBit == 0 and rect.PoseBit == 0 and rect.CondFlag ~= 0x2C0 then
                    kind = "clash_candidate"
                end
            elseif rect:get_field("Attr") ~= nil then
                kind = "push"
            elseif rect:get_field("HitNo") ~= nil and rect.TypeFlag > 0 then
                kind = "hurt"
            end

            boxes.count = boxes.count + 1
            boxes.items[boxes.count] = {
                kind = kind,
                type_flag = rect:get_field("TypeFlag"),
                offset_x_raw = rect.OffsetX.v,
                offset_y_raw = rect.OffsetY.v,
                size_x_raw = rect.SizeX.v,
                size_y_raw = rect.SizeY.v,
            }
        end
    end

    return boxes
end

local function read_projectiles(tracks)
    local work = sdk.find_type_definition("gBattle"):get_field("Work"):get_data(nil)
    local current_slots = {}
    local projectiles = { count = 0, items = {} }
    for slot, object in pairs(work.Global_work) do
        if object and not object:get_IsR0Die() and object.mpActParam and object.owner_add ~= nil then
            local team_one = object:get_IsTeam1P()
            local side = object.pl_no
            if (side == 0 or side == 1) and team_one == (side == 0) then
                local prior = tracks.slots[slot]
                local address = object:get_address()
                if not prior or prior.address ~= address or prior.side ~= side then
                    prior = { id = tracks.next_id, address = address, side = side }
                    tracks.next_id = tracks.next_id + 1
                end

                current_slots[slot] = prior
                projectiles.count = projectiles.count + 1
                projectiles.items[projectiles.count] = {
                    track_id = prior.id,
                    slot = slot,
                    owner = side == 0 and "p1" or "p2",
                    position_x_raw = object.pos.x.v,
                    position_y_raw = object.pos.y.v,
                    action_id = object.mActionId,
                    boxes = read_collision_boxes(object),
                }
            elseif side == 0 or side == 1 then
                error("projectile ownership disagrees at slot " .. tostring(slot))
            end
        end
    end

    tracks.slots = current_slots
    return projectiles
end

---@param projectile_tracks? table
---@return SF6Lab.Sample
function GameAdapter:sample(projectile_tracks)
    ---@type table<string, string>
    local diagnostics = {}

    ---@generic T
    ---@param field_path string
    ---@param read_value fun(): T?
    ---@return T?
    local function read_measurement(field_path, read_value)
        local succeeded, value = pcall(read_value)
        if not succeeded or value == nil then
            diagnostics[field_path] = succeeded and "unavailable" or tostring(value)
            return nil
        end

        return value
    end

    ---@param player REFramework.ManagedObject
    ---@param player_name string
    ---@return table<string, any>
    local function read_player_sample(player, player_name)
        local player_sample = {}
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
            player_sample[field_name] = read_measurement(player_name .. "." .. field_name, function()
                return as_number(player:get_field(field_name))
            end)
        end

        player_sample.rl_dir = read_measurement(player_name .. ".rl_dir", function()
            return player:get_field("rl_dir")
        end)
        player_sample.input_directions = read_measurement(player_name .. ".input_directions", function()
            return self:input_directions(player_sample.pl_input_new, player_sample.rl_dir)
        end)
        player_sample.position_x_raw = read_measurement(player_name .. ".position_x_raw", function()
            return player.pos.x.v
        end)
        player_sample.position_y_raw = read_measurement(player_name .. ".position_y_raw", function()
            return player.pos.y.v
        end)
        player_sample.action_id = read_measurement(player_name .. ".action_id", function()
            return player.mpActParam.ActionPart._Engine:call("get_ActionID")
        end)
        player_sample.action_frame_raw = read_measurement(player_name .. ".action_frame_raw", function()
            local action_frame = player.mpActParam.ActionPart._Engine:call("get_ActionFrame")
            return type(action_frame) == "number" and action_frame or action_frame.v
        end)

        return player_sample
    end

    local player_one, player_two = self:players()
    ---@type SF6Lab.Sample
    local sample = {
        p1 = read_player_sample(player_one, "p1"),
        p2 = read_player_sample(player_two, "p2"),
        input_callbacks = self.input_callbacks,
        applied_input_callbacks = self.inputs[2].applied,
        p1_applied_input_callbacks = self.inputs[1].applied,
        p1_applied_mask = self.inputs[1].applied_mask,
        applied_mask = self.inputs[2].applied_mask,
        native_record_state = read_measurement("native_record_state", function()
            return self:record_state()
        end),
        diagnostics = diagnostics,
        data_quality = "complete",
    }

    local players_unavailable = next(sample.p1) == nil or next(sample.p2) == nil
    local teams = read_measurement("teams", function()
        return sdk.find_type_definition("gBattle"):get_field("Team"):get_data(nil).mcTeam
    end)
    if teams then
        for index, side in ipairs({ "p1", "p2" }) do
            sample[side].super_gauge_raw = read_measurement(side .. ".super_gauge_raw", function()
                return as_number(teams[index - 1].mSuperGauge)
            end)
        end
    end

    if projectile_tracks then
        sample.p1.boxes = read_measurement("p1.boxes", function()
            return read_collision_boxes(player_one)
        end)
        sample.p2.boxes = read_measurement("p2.boxes", function()
            return read_collision_boxes(player_two)
        end)
        sample.projectiles = read_measurement("projectiles", function()
            return read_projectiles(projectile_tracks)
        end)
    end

    if players_unavailable then
        sample.data_quality = "unavailable"
    elseif next(diagnostics) ~= nil then
        sample.data_quality = "partial"
    end

    return sample
end


-- Hook registration keeps input callbacks scoped to this script generation and P2.

---@param experiment_runtime SF6Lab.ExperimentRuntime
---@param run_protected fun(callback: fun()): boolean
---@param is_current_generation fun(): boolean
function GameAdapter:install_hooks(experiment_runtime, run_protected, is_current_generation)
    ---@param type_name string
    ---@param method_name string
    ---@param before_call fun(arguments: any[])
    ---@param after_call fun(return_value: any): any
    ---@return boolean
    local function register_hook(type_name, method_name, before_call, after_call)
        local type_definition = sdk.find_type_definition(type_name)
        local method = type_definition and type_definition:get_method(method_name)
        if not method then
            return false
        end

        sdk.hook(method, before_call, after_call)
        return true
    end

    self.hooks.character_hook = register_hook("app.FBattleMediator", "UpdateGameInfo", function(arguments)
        if not is_current_generation() then
            return
        end

        run_protected(function()
            local battle_mediator = sdk.to_managed_object(arguments[2])
            local player_types = battle_mediator:get_field("PlayerType")
            if not player_types then
                self.character_ids = {}
                self.actual_control_types = {}
                return
            end

            for player_index = 0, 1 do
                self.character_ids[player_index + 1] = as_number(player_types:call("GetValue", player_index))
                self.actual_control_types[player_index + 1] = try_read(function()
                    return as_number(battle_mediator:call("GetCommandType", player_index))
                end)
            end
        end)
    end, function(return_value)
        return return_value
    end)

    self.hooks.battle_hook = register_hook("app.BattleFlow", "UpdateFrameMain", function()
        if is_current_generation() then
            run_protected(function()
                experiment_runtime:before_tick()
            end)
        end
    end, function(return_value)
        if is_current_generation() then
            run_protected(function()
                experiment_runtime:after_tick()
            end)
        end

        return return_value
    end)

    self.hooks.input_hook = register_hook("nBattle.cPlayer", "pl_input_sub", function(arguments)
        local hook_storage = thread.get_hook_storage()
        hook_storage.sf6_lab_side = nil
        if not is_current_generation() or not experiment_runtime.active then
            return
        end

        run_protected(function()
            local p1, p2 = self:players()
            local address = sdk.to_int64(arguments[2])
            if address == p2:get_address() then
                hook_storage.sf6_lab_side = 2
            elseif self.inputs[1].pending_mask ~= nil and address == p1:get_address() then
                hook_storage.sf6_lab_side = 1
            end
        end)
    end, function(return_value)
        local side = thread.get_hook_storage().sf6_lab_side
        if is_current_generation() and side then
            if side == 2 then
                self.input_callbacks = self.input_callbacks + 1
            end
            run_protected(function()
                local context = self:context()
                if experiment_runtime.active and not experiment_runtime:check_active_context(context) then
                    experiment_runtime:finish("context_lost", true)
                    return
                end

                self:inject_input(side, context)
            end)
        end

        return return_value
    end)

end


require("sf6_lab.native")(GameAdapter, {
    need = require_value,
    number = as_number,
    boolean = require_boolean,
    enums = get_enum_names,
    address = get_object_address,
})

require("sf6_lab.startup")(GameAdapter)

return GameAdapter
