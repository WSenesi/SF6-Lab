-- Pure command/state machine. No REFramework globals or wall-clock scheduling.
---@class SF6Lab.ExperimentRuntime
---@field game SF6Lab.GamePort
---@field store SF6Lab.StoragePort
---@field enabled boolean
---@field seen table<string, SF6Lab.Response>
---@field pending_responses table<string, SF6Lab.Response>
---@field ticks integer
---@field active SF6Lab.Capture?
---@field pending_setup SF6Lab.PendingSetup?
---@field pending_entry SF6Lab.PendingEntry?
local ExperimentRuntime = {}
ExperimentRuntime.__index = ExperimentRuntime


---@param value any
---@param minimum integer
---@param maximum integer
---@return boolean
local function is_integer_in_range(value, minimum, maximum)
    return type(value) == "number"
        and value == math.floor(value)
        and value >= minimum
        and value <= maximum
end

---@param value any
---@return boolean
local function is_input_mask(value)
    return is_integer_in_range(value, 0, 1023) and (value & 3) ~= 3 and (value & 12) ~= 12
end

---@param condition boolean
---@param message string
---@return nil
local function require_condition(condition, message)
    if not condition then
        error(message, 0)
    end
end

---@param value any
---@param maximum_length integer
---@return boolean
local function is_dense_array(value, maximum_length)
    if type(value) ~= "table" or #value < 1 or #value > maximum_length then
        return false
    end

    local entry_count = 0
    for key in pairs(value) do
        if not is_integer_in_range(key, 1, #value) then
            return false
        end

        entry_count = entry_count + 1
    end

    return entry_count == #value
end

---@param command_id any
---@return boolean
local function is_command_id(command_id)
    return type(command_id) == "string"
        and #command_id >= 1
        and #command_id <= 64
        and not command_id:find("[^A-Za-z0-9_%-]")
end


---@type table<string, table<string, boolean>>
local allowed_arguments = {
    ping = {},
    status = {},
    flow_status = {},
    flow_probe = {},
    enter_training = {},
    stop = {},
    control = { enabled = true },
    setup = {
        character_id = true,
        control_type = true,
        color_id = true,
        costume_id = true,
    },
    observe = { frames = true, metadata = true, capture_boxes = true },
    sequence = {
        steps = true,
        metadata = true,
        direction_mode = true,
        capture_boxes = true,
        target_action = true,
    },
    play = {
        slot = true,
        frames = true,
        metadata = true,
    },
    slots_export = { slot = true },
    slots_import = { slot = true, inputs = true },
    setting_guard = { value = true },
}


---@generic T
---@param value T
---@return T
local function copy_table_value(value)
    if type(value) ~= "table" then
        return value
    end

    local copied_value = {}
    for key, child_value in pairs(value) do
        copied_value[key] = copy_table_value(child_value)
    end

    return copied_value
end


---@param capture SF6Lab.Capture
---@param completed boolean
---@return SF6Lab.ActionEvent[] events
---@return SF6Lab.TargetActionResult? result
local function summarize_actions(capture, completed)
    local events = {}
    local previous = capture.initial_sample and capture.initial_sample.p2
    local complete_actions = previous ~= nil and type(previous.action_id) == "number"
    local first_target_event, target_restart_candidate
    local other_action_observed = false

    for _, sample in ipairs(capture.samples) do
        local current = sample.p2
        local previous_id = previous and previous.action_id
        local previous_frame = previous and previous.action_frame_raw
        local current_id = current and current.action_id
        if type(previous_id) ~= "number" or type(current_id) ~= "number" then
            complete_actions = false
        else
            local kind
            if current_id ~= previous_id then
                kind = "action_changed"
            elseif type(previous_frame) == "number" and type(current.action_frame_raw) == "number"
                and current.action_frame_raw < previous_frame then
                kind = "same_action_frame_reset_candidate"
            end

            if kind then
                local event = {
                    kind = kind,
                    sample_index = sample.sample_index,
                    callback_tick = sample.callback_tick,
                    from_action_id = previous_id,
                    action_id = current_id,
                    action_frame_raw = current.action_frame_raw,
                }
                events[#events + 1] = event
                if capture.target_action and current_id == capture.target_action.action_id then
                    if kind == "action_changed" and not first_target_event then
                        first_target_event = event
                    elseif kind == "same_action_frame_reset_candidate" then
                        target_restart_candidate = true
                    end
                elseif kind == "action_changed" then
                    other_action_observed = true
                end
            end
        end

        previous = current
    end

    if not capture.target_action then
        return events, nil
    end

    local outcome = "not_observed"
    if first_target_event then
        outcome = "triggered"
    elseif not completed or not complete_actions or target_restart_candidate then
        outcome = "inconclusive"
    elseif other_action_observed then
        outcome = "other_action"
    end

    return events, {
        target = capture.target_action,
        outcome = outcome,
        first_sample_index = first_target_event and first_target_event.sample_index,
        first_callback_tick = first_target_event and first_target_event.callback_tick,
        observation_completed = completed,
        action_samples_complete = complete_actions,
        same_action_restart_candidate = target_restart_candidate == true,
    }
end


---@param game_adapter SF6Lab.GamePort
---@param bridge_storage SF6Lab.StoragePort
---@return SF6Lab.ExperimentRuntime
function ExperimentRuntime.new(game_adapter, bridge_storage)
    return setmetatable({
        game = game_adapter,
        store = bridge_storage,
        enabled = false,
        seen = {},
        pending_responses = {},
        ticks = 0,
    }, ExperimentRuntime)
end

---@return SF6Lab.Context
function ExperimentRuntime:context()
    local context_available, context_or_error = pcall(self.game.context, self.game)
    return context_available and context_or_error
        or { offline_training = false, error = tostring(context_or_error) }
end

---@return SF6Lab.Status
function ExperimentRuntime:status()
    return {
        version = "0.1.0",
        enabled = self.enabled,
        player = 2,
        callback_ticks = self.ticks,
        context = self:context(),
        capabilities = self.game:capabilities(),
        active = self.active and {
            id = self.active.id,
            op = self.active.op,
            sample_count = #self.active.samples,
            target_frames = self.active.frames,
        } or nil,
        setup = self.pending_setup and {
            id = self.pending_setup.id,
            poll_count = self.pending_setup.poll_count,
            ready_count = self.pending_setup.ready_count,
        } or nil,
        entry = self.pending_entry and {
            id = self.pending_entry.id,
            poll_count = self.pending_entry.poll_count,
            last_result = self.pending_entry.last_result,
        } or nil,
    }
end

---@param command_id string
---@param response_status SF6Lab.ResponseStatus
---@param result table<string, any>?
---@param error_message string?
---@return SF6Lab.Response
function ExperimentRuntime:respond(command_id, response_status, result, error_message)
    local response = {
        schema = 1,
        id = command_id,
        status = response_status,
        result = result,
        error = error_message,
    }

    self.seen[command_id] = response -- Execution deduplication is separate from publication.
    self.pending_responses[command_id] = response
    local published, publication_error = pcall(self.store.write_response, self.store, command_id, response)
    if published then
        self.pending_responses[command_id] = nil
    elseif response_status == "accepted" then
        error("accepted receipt was not persisted: " .. tostring(publication_error), 0)
    end

    return response
end

---@return table<string, string> publication_errors
function ExperimentRuntime:retry_pending_responses()
    local publication_errors = {}
    for command_id, response in pairs(self.pending_responses) do
        local published, publication_error = pcall(self.store.write_response, self.store, command_id, response)
        if published then
            self.pending_responses[command_id] = nil
        else
            publication_errors[command_id] = tostring(publication_error)
        end
    end

    return publication_errors
end

---@param command_id string
---@param existing_response SF6Lab.Response
---@return SF6Lab.Response
function ExperimentRuntime:recover_response(command_id, existing_response)
    if existing_response.status == "accepted" or existing_response.status == "running" then
        local result = copy_table_value(existing_response.result or {})
        result.reason = "interrupted_prior_generation"
        result.previous_status = existing_response.status
        if result.native_request_attempted == false then
            result.native_request_attempted = nil -- The accepted receipt precedes a possible native call.
        end
        return self:respond(command_id, "unknown", result,
            "prior execution result is unknown; command will not be replayed")
    end

    if existing_response.status == "unknown" then
        return self:respond(command_id, "unknown", existing_response.result, existing_response.error)
    end

    self.seen[command_id] = existing_response
    return existing_response
end

---@param requires_mutation boolean
---@return SF6Lab.Context
function ExperimentRuntime:require_context(requires_mutation)
    local context = self:context()
    require_condition(context.offline_training == true and context.token ~= nil, "offline training context unconfirmed")
    if requires_mutation then
        require_condition(self.enabled, "enable scripted input with the control command or in-game panel first")
        require_condition(context.paused ~= true, "close the pause/menu state before a mutation")
    end

    return context
end

---@param enabled boolean
---@return string[] cleanup_errors
function ExperimentRuntime:set_enabled(enabled)
    require_condition(not enabled or not self.pending_entry, "busy: training entry is pending")
    self.enabled = enabled == true
    if not self.enabled then
        if self.pending_entry or self.pending_setup or (self.active and self.active.op ~= "observe") then
            local _, cleanup_errors = self:stop("control_disabled")
            return cleanup_errors
        end

        return self:cleanup()
    end

    return {}
end

---@param reason string
---@param failed boolean
---@return SF6Lab.Response?
---@return string[] cleanup_errors
function ExperimentRuntime:finish(reason, failed)
    local capture = self.active
    if not capture then
        return nil, {}
    end

    self.active = nil
    local observation_completed = reason == "completed"
    local cleanup_errors = self:cleanup()

    if #cleanup_errors > 0 then
        failed = true
        reason = reason .. "; cleanup_failed"
    end

    local action_events, target_result
    if capture.op == "sequence" then
        action_events, target_result = summarize_actions(capture, observation_completed)
    end

    local trace = {
        schema = 1,
        id = capture.id,
        operation = capture.op,
        players = capture.steps and capture.steps[1].p1_mask ~= nil and { 1, 2 } or nil,
        player = (not capture.steps or capture.steps[1].p1_mask == nil) and 2 or nil,
        evidence = "unverified-runtime",
        phase = "BattleFlow.UpdateFrameMain/post",
        clock = "callback_ticks_uncalibrated",
        metadata = capture.metadata,
        initial_context = capture.context,
        initial_settings = capture.initial_settings,
        steps = capture.steps,
        direction_mode = capture.direction_mode,
        initial_sample = capture.initial_sample,
        initial_sample_error = capture.initial_sample_error,
        initial_sample_phase = capture.initial_sample and "command_acceptance/pre",
        action_events = action_events,
        target_result = target_result,
        slot = capture.slot,
        reason = reason,
        samples = capture.samples,
        diagnostics = capture.diagnostics,
        data_quality = capture.data_quality,
        cleanup_errors = cleanup_errors,
    }

    local trace_saved, trace_path_or_error = pcall(self.store.write_trace, self.store, capture.id, trace)
    if not trace_saved then
        return self:respond(capture.id, "failed", {
            sample_count = #capture.samples,
            reason = "trace_write_failed",
            diagnostics = capture.diagnostics,
            data_quality = capture.data_quality,
            cleanup_errors = cleanup_errors,
            target_result = target_result,
        }, "trace_write_failed: " .. tostring(trace_path_or_error)), cleanup_errors
    end

    return self:respond(capture.id, failed and "failed" or "completed", {
        trace_file = trace_path_or_error,
        sample_count = #capture.samples,
        reason = reason,
        diagnostics = capture.diagnostics,
        data_quality = capture.data_quality,
        cleanup_errors = cleanup_errors,
        target_result = target_result,
    }, failed and reason or nil), cleanup_errors
end

---@return string[] cleanup_errors
function ExperimentRuntime:cleanup()
    local cleanup_errors = {}
    for _, cleanup_method in ipairs({ "release_input", "stop_playback" }) do
        local cleanup_succeeded, cleanup_error = pcall(self.game[cleanup_method], self.game)
        if not cleanup_succeeded then
            cleanup_errors[#cleanup_errors + 1] = cleanup_method .. ": " .. tostring(cleanup_error)
        end
    end

    return cleanup_errors
end

---@param reason string?
---@param failed boolean?
---@return SF6Lab.Response?
---@return string[] cleanup_errors
function ExperimentRuntime:stop(reason, failed)
    if self.pending_entry then
        return self:finish_entry(reason or "interrupted", "unknown")
    end

    if self.pending_setup then
        local cleanup_errors = self:cleanup()
        return self:finish_setup(reason or "interrupted", "unknown", nil, cleanup_errors), cleanup_errors
    end

    if self.active then
        return self:finish(reason or "interrupted", failed == true)
    end

    -- A previous cleanup may have failed after the capture was finalized.
    return nil, self:cleanup()
end


-- Entry navigation runs only during the engine update phase and owns no battle input.

---@param entry SF6Lab.PendingEntry
---@return table<string, any>
local function entry_result(entry)
    local result = copy_table_value(entry.last_result)
    result.operation = "enter_training"
    result.poll_count = entry.poll_count
    result.native_request_cancellable = false
    return result
end

---@param reason string
---@param response_status SF6Lab.ResponseStatus
---@param error_message string?
---@return SF6Lab.Response
---@return string[] cleanup_errors
function ExperimentRuntime:finish_entry(reason, response_status, error_message)
    local entry = self.pending_entry
    ---@cast entry SF6Lab.PendingEntry
    self.pending_entry = nil
    self.enabled = false
    local cleanup_errors = self:cleanup()
    if entry.state then
        local cancelled, cancel_error = pcall(self.game.cancel_entry, self.game, entry.state)
        if not cancelled then
            cleanup_errors[#cleanup_errors + 1] = "cancel_entry: " .. tostring(cancel_error)
        end
    end

    if #cleanup_errors > 0 then
        response_status = "unknown"
        error_message = (error_message and error_message .. "; " or "") .. table.concat(cleanup_errors, "; ")
    end

    local result = entry_result(entry)
    result.reason = reason
    result.cleanup_errors = cleanup_errors
    if response_status == "unknown" then
        error_message = (error_message and error_message .. "; " or "")
            .. "training entry result is unknown; later navigation stopped, issued native requests are not undone"
    end

    return self:respond(entry.id, response_status, result, error_message), cleanup_errors
end

---@return nil
function ExperimentRuntime:poll_entry()
    local entry = self.pending_entry
    if not entry then
        return
    end

    entry.poll_count = entry.poll_count + 1
    local polled, update_or_error = pcall(self.game.poll_entry, self.game, entry.state)
    if not polled then
        if entry.state and entry.state.last_result then
            entry.last_result = copy_table_value(entry.state.last_result)
        end

        self:finish_entry("entry_poll_failed", "unknown", tostring(update_or_error))
        return
    end

    ---@cast update_or_error SF6Lab.EntryUpdate
    local previous_stage = entry.last_result.stage
    entry.last_result = copy_table_value(update_or_error.result or {})
    local complete = update_or_error.status == "completed"
    if complete and not entry.ready_callback_tick then
        entry.ready_callback_tick = self.ticks
    elseif not complete then
        entry.ready_callback_tick = nil
    end

    if (complete and self.ticks > entry.ready_callback_tick)
        or (update_or_error.status ~= "running" and not complete) then
        self:finish_entry(entry.last_result.reason or update_or_error.status,
            update_or_error.status, update_or_error.error)
        return
    end

    if entry.poll_count >= 18000 then
        self:finish_entry("entry_poll_limit", "unknown")
    elseif entry.last_result.stage ~= previous_stage or entry.poll_count % 60 == 0 then
        self:respond(entry.id, "running", entry_result(entry))
    end
end


-- Native setup owns a wait, not the engine's scene transition.

---@param setup SF6Lab.PendingSetup
---@return table<string, any>
local function setup_result(setup)
    return {
        before = setup.plan.before,
        desired = setup.plan.desired,
        requested = setup.plan.requested,
        last_snapshot = setup.last_snapshot,
        poll_count = setup.poll_count,
        native_request_attempted = setup.native_request_attempted,
        native_request_cancellable = false,
        start_callback_tick = setup.start_callback_tick,
        selection_events = setup.plan.selection and setup.plan.selection.events,
    }
end

---@param reason string
---@param response_status SF6Lab.ResponseStatus
---@param error_message string?
---@param cleanup_errors string[]?
---@return SF6Lab.Response
function ExperimentRuntime:finish_setup(reason, response_status, error_message, cleanup_errors)
    local setup = self.pending_setup
    ---@cast setup SF6Lab.PendingSetup
    self.pending_setup = nil
    local result = setup_result(setup)
    result.reason = reason
    result.callback_tick = self.ticks
    result.cleanup_errors = cleanup_errors
    if response_status == "unknown" then
        self.enabled = false
        error_message = (error_message and error_message .. "; " or "")
            .. "native setup result is unknown; stopping the wait does not cancel the native request"
    end

    return self:respond(setup.id, response_status, result, error_message)
end

---@return nil
function ExperimentRuntime:poll_setup()
    local setup = self.pending_setup
    if not setup then
        return
    end

    setup.poll_count = setup.poll_count + 1
    if not setup.native_request_attempted then
        setup.native_request_attempted = true
        local applied, apply_error = pcall(self.game.apply_setup, self.game, setup.plan)
        if not applied then
            self:finish_setup("setup_apply_failed", "unknown", tostring(apply_error))
            return
        end
    end

    local checked, check_or_error = pcall(self.game.check_setup, self.game, setup.plan)
    if not checked then
        self:finish_setup("setup_read_failed", "unknown", tostring(check_or_error))
        return
    end

    ---@cast check_or_error SF6Lab.SetupCheck
    setup.last_snapshot = check_or_error.snapshot
    if check_or_error.ready and not check_or_error.p1_preserved then
        self:finish_setup("p1_changed", "unknown")
        return
    end

    if check_or_error.ready and check_or_error.matched and check_or_error.p1_preserved then
        setup.ready_count = setup.ready_count + 1
        if setup.ready_count == 1 then
            setup.ready_callback_tick = self.ticks
        elseif self.ticks > setup.ready_callback_tick then
            self:finish_setup("completed", "completed")
            return
        end
    else
        setup.ready_count = 0
        setup.ready_callback_tick = nil
    end

    if setup.poll_count >= 1800 then
        self:finish_setup("setup_timeout", "unknown")
    end
end


---@param command any
---@return SF6Lab.Response?
function ExperimentRuntime:reject_stale(command)
    if type(command) == "table" and is_command_id(command.id) then
        if self.seen[command.id] then
            return self.seen[command.id]
        end

        local existing_response = self.store:read_response(command.id)
        if existing_response then
            return self:recover_response(command.id, existing_response)
        end

        return self:respond(command.id, "failed", nil, "startup_stale_command: submit a new ID after startup")
    end
end

---@param command any
---@return SF6Lab.Response?
function ExperimentRuntime:recover_startup(command)
    for _, command_id in ipairs(self.store:list_response_ids()) do
        if not self.seen[command_id] then
            local existing_response = self.store:read_response(command_id)
            if existing_response and (existing_response.status == "accepted"
                or existing_response.status == "running" or existing_response.status == "unknown") then
                self:recover_response(command_id, existing_response)
            end
        end
    end

    return self:reject_stale(command)
end

---@param command SF6Lab.Command
---@return SF6Lab.Response
function ExperimentRuntime:dispatch(command)
    local operation, arguments = command.op, command.args
    require_condition(command.schema == 1 and type(arguments) == "table", "invalid command envelope")
    for key in pairs(command) do
        require_condition(key == "schema" or key == "id" or key == "op" or key == "args", "unknown envelope field")
    end

    require_condition(allowed_arguments[operation] ~= nil, "unsupported operation")
    for key in pairs(arguments) do
        require_condition(allowed_arguments[operation][key] == true, "unknown argument: " .. tostring(key))
    end

    if operation == "ping" or operation == "status" then
        return self:respond(command.id, "completed", self:status())
    end

    if operation == "flow_status" then
        return self:respond(command.id, "completed", self.game:flow_status())
    end

    if operation == "flow_probe" then
        return self:respond(command.id, "completed", self.game:flow_probe())
    end

    if operation == "stop" then
        local _, cleanup_errors = self:stop("interrupted")
        local result = self:status()
        result.cleanup_errors = cleanup_errors
        return self:respond(command.id, #cleanup_errors > 0 and "failed" or "completed", result,
            #cleanup_errors > 0 and "cleanup_failed" or nil)
    end

    if operation == "control" then
        require_condition(type(arguments.enabled) == "boolean", "enabled must be a boolean")
        if arguments.enabled then
            require_condition(not self.pending_entry, "busy: training entry is pending")
            self:require_context(false)
            self:respond(command.id, "accepted", {})
        end

        local cleanup_errors = self:set_enabled(arguments.enabled)
        local result = self:status()
        result.cleanup_errors = cleanup_errors
        return self:respond(command.id, #cleanup_errors > 0 and "failed" or "completed", result,
            #cleanup_errors > 0 and "cleanup_failed" or nil)
    end

    require_condition(not self.pending_entry, "busy: training entry is pending")
    require_condition(not self.pending_setup, "busy: a native setup is already pending")
    if operation == "enter_training" then
        require_condition(not self.active, "busy: an experiment is already active")
        self.enabled = false
        local cleanup_errors = self:cleanup()
        require_condition(#cleanup_errors == 0, "entry not started: " .. table.concat(cleanup_errors, "; "))
        local entry = {
            id = command.id,
            poll_count = 0,
            last_result = { stage = "accepted" },
        }
        self:respond(command.id, "accepted", entry_result(entry))
        self.pending_entry = entry
        local begun, state_or_error = pcall(self.game.begin_entry, self.game)
        if not begun then
            local response = self:finish_entry("entry_begin_failed", "unknown", tostring(state_or_error))
            return response
        end

        entry.state = state_or_error
        entry.last_result.stage = "starting"
        return self:respond(command.id, "running", entry_result(entry))
    end

    if operation == "setup" then
        require_condition(next(arguments) ~= nil, "setup requires at least one field")
        for field_name, value in pairs(arguments) do
            require_condition(is_integer_in_range(value, 0, field_name == "control_type" and 1 or 2147483647),
                "invalid setup " .. field_name)
        end

        self:require_context(true)
        require_condition(self.game:capabilities().battle_hook == true, "battle callback unavailable")
        local plan = self.game:prepare_setup(arguments)
        local stop_response, cleanup_errors = self:stop("setup_requested")
        require_condition(#cleanup_errors == 0, "setup not started: " .. table.concat(cleanup_errors, "; "))
        require_condition(not stop_response or stop_response.status ~= "failed",
            "setup not started: prior experiment stop failed")
        local setup = {
            id = command.id,
            plan = plan,
            poll_count = 0,
            ready_count = 0,
            native_request_attempted = false,
            start_callback_tick = self.ticks,
            last_snapshot = plan.before,
        }
        self:respond(command.id, "accepted", setup_result(setup))
        self.pending_setup = setup
        return self:respond(command.id, "running", setup_result(setup))
    end

    require_condition(not self.active, "busy: an experiment is already active")

    local context = self:require_context(operation ~= "observe" and operation ~= "slots_export")
    if arguments.capture_boxes ~= nil then
        require_condition(type(arguments.capture_boxes) == "boolean", "capture_boxes must be boolean")
    end

    if arguments.metadata ~= nil then
        require_condition(type(arguments.metadata) == "table", "metadata must be an object")
        for key in pairs(arguments.metadata) do
            require_condition(type(key) == "string", "metadata must be an object")
        end
    end

    if operation == "observe" or operation == "play" then
        require_condition(is_integer_in_range(arguments.frames, 1, 3600), "frames must be 1..3600")
    end

    if operation == "slots_export" or operation == "slots_import" or operation == "play" then
        require_condition(is_integer_in_range(arguments.slot, 0, 7), "slot must be 0..7")
    end

    local target_frames = arguments.frames
    if operation == "sequence" then
        local direction_mode = arguments.direction_mode
        if direction_mode == nil then
            direction_mode = "absolute"
        end
        require_condition(direction_mode == "absolute" or direction_mode == "relative_initial"
            or direction_mode == "relative_current", "invalid direction_mode")
        if arguments.target_action ~= nil then
            local target = arguments.target_action
            require_condition(type(target) == "table"
                and is_integer_in_range(target.character_id, 0, 2147483647)
                and is_integer_in_range(target.action_id, 0, 2147483647), "invalid target_action")
            for key in pairs(target) do
                require_condition(key == "character_id" or key == "action_id", "unknown target_action field")
            end

            require_condition(context.character_ids ~= nil and context.character_ids[2] == target.character_id,
                "target_action character_id does not match current P2")
        end

        require_condition(is_dense_array(arguments.steps, 3600), "steps must be a dense nonempty array")
        local shared = type(arguments.steps[1]) == "table" and arguments.steps[1].p1_mask ~= nil
        target_frames = 0
        for _, input_step in ipairs(arguments.steps) do
            require_condition(
                type(input_step) == "table"
                    and ((shared and is_input_mask(input_step.p1_mask) and is_input_mask(input_step.p2_mask))
                        or (not shared and is_input_mask(input_step.mask)))
                    and is_integer_in_range(input_step.frames, 1, 3600),
                "invalid sequence step"
            )

            for key in pairs(input_step) do
                require_condition(key == "frames" or (shared and (key == "p1_mask" or key == "p2_mask"))
                    or (not shared and key == "mask"), "unknown step field")
            end

            target_frames = target_frames + input_step.frames
        end

        require_condition(target_frames <= 3600, "sequence exceeds 3600 callback frames")
        require_condition(self.game:capabilities().input_hook == true, "P2 input hook unavailable")
    end

    if operation == "observe" or operation == "sequence" or operation == "play" then
        require_condition(self.game:capabilities().battle_hook == true, "battle callback unavailable")
    end

    if operation == "sequence" or operation == "play" or operation == "slots_import" then
        require_condition(self.game:playback_idle() == true, "native playback/recording is active or its state is unknown")
    end

    if operation == "slots_import" then
        require_condition(is_dense_array(arguments.inputs, 3600), "inputs must be a dense array of length 1..3600")
        for _, input_mask in ipairs(arguments.inputs) do
            require_condition(is_input_mask(input_mask), "invalid input mask")
        end

        local previous_slot = self.game:export_slot(arguments.slot)
        require_condition(
            is_integer_in_range(previous_slot.capacity, 1, 100000) and #arguments.inputs <= previous_slot.capacity,
            "slot is unallocated or capacity is insufficient"
        )

        local backup_path = self.store:write_backup(command.id, {
            schema = 1,
            context = context,
            slot = previous_slot,
        })
        self:respond(command.id, "accepted", { backup_file = backup_path })

        local imported_slot
        local import_succeeded, import_error = pcall(function()
            self.game:import_slot(arguments.slot, arguments.inputs)
            imported_slot = self.game:export_slot(arguments.slot)
            require_condition(
                imported_slot.frame == #arguments.inputs
                    and imported_slot.num == #arguments.inputs
                    and imported_slot.valid == true,
                "slot readback metadata mismatch"
            )

            for input_index, input_mask in ipairs(arguments.inputs) do
                require_condition(imported_slot.inputs[input_index] == input_mask, "slot input readback mismatch")
            end
        end)

        if not import_succeeded then
            local restore_succeeded, restore_error = pcall(function()
                self.game:restore_slot(arguments.slot, previous_slot)
                local restored_slot = self.game:export_slot(arguments.slot)
                require_condition(
                    restored_slot.frame == previous_slot.frame
                        and restored_slot.num == previous_slot.num
                        and restored_slot.valid == previous_slot.valid
                        and restored_slot.active == previous_slot.active
                        and restored_slot.weight == previous_slot.weight,
                    "slot restore metadata mismatch"
                )

                for input_index, input_mask in ipairs(previous_slot.inputs) do
                    require_condition(restored_slot.inputs[input_index] == input_mask, "slot restore input mismatch")
                end
            end)

            error(
                tostring(import_error) .. "; backup=" .. backup_path .. "; restored=" .. tostring(restore_succeeded)
                    .. (restore_succeeded and "" or "; restore_error=" .. tostring(restore_error)),
                0
            )
        end

        return self:respond(command.id, "completed", { backup_file = backup_path, slot = imported_slot })
    elseif operation == "slots_export" then
        return self:respond(command.id, "completed", self.game:export_slot(arguments.slot))
    elseif operation == "setting_guard" then
        require_condition(
            is_integer_in_range(arguments.value, 0, 2147483647),
            "value must be a nonnegative integer enum value"
        )

        local previous_guard = self.game:get_guard()
        require_condition(self.game:guard_values()[arguments.value] ~= nil, "guard enum value unavailable on this build")
        self:respond(command.id, "accepted", { before = previous_guard })

        local updated_guard
        local guard_applied, guard_error = pcall(function()
            self.game:set_guard(arguments.value)
            updated_guard = self.game:get_guard()
            require_condition(updated_guard == arguments.value, "guard readback mismatch")
        end)

        if not guard_applied then
            local restore_succeeded, restore_error = pcall(function()
                self.game:set_guard(previous_guard)
                require_condition(self.game:get_guard() == previous_guard, "guard restore mismatch")
            end)

            error(
                tostring(guard_error) .. "; before=" .. tostring(previous_guard)
                    .. "; restored=" .. tostring(restore_succeeded)
                    .. (restore_succeeded and "" or "; restore_error=" .. tostring(restore_error)),
                0
            )
        end

        return self:respond(command.id, "completed", { before = previous_guard, after = updated_guard })
    end

    local projectile_tracks = arguments.capture_boxes and { slots = {}, next_id = 1 } or nil
    local initial_sample, initial_sample_error
    if operation == "sequence" then
        local sampled, sample_or_error = pcall(self.game.sample, self.game, projectile_tracks)
        if sampled then
            initial_sample = sample_or_error
        else
            initial_sample_error = tostring(sample_or_error)
        end

        if arguments.direction_mode == "relative_initial" then
            require_condition(initial_sample ~= nil and initial_sample.p2 ~= nil
                and type(initial_sample.p2.rl_dir) == "boolean", "initial P2 facing unavailable")
            if arguments.steps[1].p1_mask ~= nil then
                require_condition(initial_sample.p1 and type(initial_sample.p1.rl_dir) == "boolean",
                    "initial P1 facing unavailable")
            end
        end
    end

    self:respond(command.id, "accepted", {}) -- Persist intent before any game effect.
    self.active = {
        id = command.id,
        op = operation,
        frames = target_frames,
        steps = copy_table_value(arguments.steps),
        direction_mode = operation == "sequence" and (arguments.direction_mode or "absolute") or nil,
        target_action = copy_table_value(arguments.target_action),
        initial_sample = initial_sample,
        projectile_tracks = projectile_tracks,
        initial_sample_error = initial_sample_error,
        slot = arguments.slot,
        metadata = copy_table_value(arguments.metadata or {}),
        context = context,
        samples = {},
        diagnostics = {},
        data_quality = "unavailable",
        step = 1,
        step_frames = 0,
    }

    if operation == "play" then
        self.active.initial_settings = self.game:start_playback(arguments.slot)
    end

    return self:respond(command.id, "running", { target_frames = target_frames })
end

---@param command any
---@return SF6Lab.Response? response
---@return string? validation_error
function ExperimentRuntime:submit(command)
    if type(command) ~= "table" or not is_command_id(command.id) then
        return nil, "invalid command ID"
    end

    if self.seen[command.id] then
        return self.seen[command.id]
    end

    local existing_response = self.store:read_response(command.id)
    if existing_response then
        return self:recover_response(command.id, existing_response)
    end

    local dispatch_succeeded, response_or_error = pcall(self.dispatch, self, command)
    if dispatch_succeeded then
        return response_or_error
    end

    if self.active and self.active.id == command.id then
        local response = self:finish(tostring(response_or_error), true)
        return response
    end

    return self:respond(command.id, "failed", nil, tostring(response_or_error))
end

---@param context SF6Lab.Context?
---@return boolean
function ExperimentRuntime:check_active_context(context)
    context = context or self:context()
    return context.offline_training == true and context.token == self.active.context.token
end

---@return nil
function ExperimentRuntime:before_tick()
    self.ticks = self.ticks + 1
    if not self.active then
        return
    end

    local context = self:context()
    if not self:check_active_context(context) then
        self:finish("context_lost", true)
        return
    end

    local capture = self.active
    ---@cast capture SF6Lab.Capture
    if context.paused then
        capture.tick_started = false
        self.game:release_input()
        return
    end

    capture.tick_started = true
    if capture.op == "sequence" then
        if not self.enabled then
            self:finish("control_disabled", true)
            return
        end

        local input_steps = capture.steps
        ---@cast input_steps SF6Lab.InputStep[]
        local initial_facing = capture.initial_sample and capture.initial_sample.p2
            and capture.initial_sample.p2.rl_dir
        local step = input_steps[capture.step]
        local p1_facing = capture.initial_sample and capture.initial_sample.p1 and capture.initial_sample.p1.rl_dir
        local input_prepared, input_error = pcall(self.game.set_input, self.game,
            step.mask or step.p2_mask, capture.direction_mode, initial_facing, step.p1_mask, p1_facing)
        if not input_prepared then
            self:finish(tostring(input_error), true)
        end
    end
end

---@return nil
function ExperimentRuntime:after_tick()
    local capture = self.active
    if not capture or not capture.tick_started then
        return
    end

    capture.tick_started = false
    if not self:check_active_context() then
        self:finish("context_lost", true)
        return
    end

    local shared = capture.steps and capture.steps[1].p1_mask ~= nil
    if capture.op == "sequence" and not shared and not self.game:input_confirmed() then
        self:finish("P2 input callback was not observed within battle callback", true)
        return
    end

    local sample_read, sample_or_error = pcall(self.game.sample, self.game, capture.projectile_tracks)
    if not sample_read then
        self:finish("sample_failed: " .. tostring(sample_or_error), true)
        return
    end

    sample_or_error.callback_tick = self.ticks
    sample_or_error.sample_index = #capture.samples + 1
    if capture.op == "sequence" then
        local input_steps = capture.steps
        ---@cast input_steps SF6Lab.InputStep[]
        local step = input_steps[capture.step]
        sample_or_error.requested_mask = step.mask or step.p2_mask
        sample_or_error.p1_requested_mask = step.p1_mask
    end

    capture.samples[#capture.samples + 1] = sample_or_error
    if #capture.samples == 1 then
        capture.data_quality = sample_or_error.data_quality
    end

    for field_name, diagnostic in pairs(sample_or_error.diagnostics) do
        if capture.diagnostics[field_name] == nil then
            capture.diagnostics[field_name] = diagnostic
        end
    end

    if sample_or_error.data_quality == "unavailable" then
        capture.data_quality = "unavailable"
        self:finish("sample_unavailable", true)
        return
    end

    if sample_or_error.data_quality == "partial" then
        capture.data_quality = "partial"
    end

    if shared then
        local failure
        if not self.game:input_confirmed() then
            failure = "missing player input callback"
        else
            for side = 1, 2 do
                local player = sample_or_error["p" .. side]
                local applied = side == 1 and sample_or_error.p1_applied_mask or sample_or_error.applied_mask
                if not player or player.pl_input_new ~= applied or player.pl_sw_new ~= applied then
                    failure = "P" .. side .. " battle input differs from injected input"
                    break
                end
            end
        end
        if failure then
            self:finish(failure .. " at shared frame " .. #capture.samples, true)
            return
        end
    end

    if #capture.samples >= capture.frames then
        self:finish("completed", false)
        return
    end

    if capture.op == "sequence" then
        local input_steps = capture.steps
        ---@cast input_steps SF6Lab.InputStep[]
        capture.step_frames = capture.step_frames + 1
        if capture.step_frames >= input_steps[capture.step].frames then
            capture.step = capture.step + 1
            capture.step_frames = 0
        end
    end
end


return ExperimentRuntime
