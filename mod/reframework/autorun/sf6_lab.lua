-- SF6 Lab entry point. No control is enabled on load or script reset.
local ExperimentRuntime = require("sf6_lab.core")
local GameAdapter = require("sf6_lab.game")
local BridgeStorage = require("sf6_lab.storage")


local previous_shutdown_error
if _G.sf6_lab_shutdown then
    local stopped, cleanup_errors = pcall(_G.sf6_lab_shutdown)
    if not stopped then
        previous_shutdown_error = tostring(cleanup_errors)
        log.error("[SF6 Lab] " .. previous_shutdown_error)
    elseif cleanup_errors and #cleanup_errors > 0 then
        previous_shutdown_error = table.concat(cleanup_errors, "; ")
    end
end

local script_generation = (_G.sf6_lab_generation or 0) + 1
_G.sf6_lab_generation = script_generation

---@return boolean
local function is_current_generation()
    return _G.sf6_lab_generation == script_generation
end


local game_adapter, bridge_storage = GameAdapter.new(), BridgeStorage.new()
local experiment_runtime = ExperimentRuntime.new(game_adapter, bridge_storage)
---@type string?
local last_runtime_error = previous_shutdown_error
---@type string?
local last_publication_error

---@param callback fun()
---@return boolean succeeded
local function execute_safely(callback)
    local succeeded, callback_error = pcall(callback)
    if not succeeded then
        last_runtime_error = tostring(callback_error)
        experiment_runtime.enabled = false
        local stopped, stop_result_or_error, cleanup_errors = pcall(experiment_runtime.stop, experiment_runtime,
            "runtime_error: " .. last_runtime_error, true)
        if not stopped then
            last_runtime_error = last_runtime_error .. "; stop_failed: " .. tostring(stop_result_or_error)
        elseif #cleanup_errors > 0 then
            last_runtime_error = last_runtime_error .. "; " .. table.concat(cleanup_errors, "; ")
        end

        log.error("[SF6 Lab] " .. last_runtime_error)
    end

    return succeeded
end

---@param reason string
---@return string[] cleanup_errors
local function stop_with_diagnostics(reason)
    local _, cleanup_errors = experiment_runtime:stop(reason)
    if #cleanup_errors > 0 then
        last_runtime_error = "cleanup_failed: " .. table.concat(cleanup_errors, "; ")
        log.error("[SF6 Lab] " .. last_runtime_error)
    end

    return cleanup_errors
end

---@return string[] cleanup_errors
_G.sf6_lab_shutdown = function()
    experiment_runtime.enabled = false
    return stop_with_diagnostics("script_reset")
end


-- Recover prior receipts once, then consume the old mailbox without executing it.
local startup_consumed = execute_safely(function()
    experiment_runtime:recover_startup(bridge_storage:read_command())
end)
execute_safely(function()
    game_adapter:install_hooks(experiment_runtime, execute_safely, is_current_generation)
end)

local poll_frame_count = 0
re.on_frame(function()
    if not is_current_generation() then
        return
    end

    execute_safely(function()
        if experiment_runtime.active and not experiment_runtime:check_active_context() then
            experiment_runtime:finish("context_lost", true)
        end

        poll_frame_count = poll_frame_count + 1
        if poll_frame_count >= 6 then
            poll_frame_count = 0
            local publication_errors = experiment_runtime:retry_pending_responses()
            local error_messages = {}
            for command_id, publication_error in pairs(publication_errors) do
                error_messages[#error_messages + 1] = command_id .. ": " .. publication_error
            end

            table.sort(error_messages)
            local publication_error = #error_messages > 0 and table.concat(error_messages, "; ") or nil
            if publication_error and publication_error ~= last_publication_error then
                log.error("[SF6 Lab] response publication pending: " .. publication_error)
            end

            last_publication_error = publication_error
            local command = bridge_storage:read_command()
            if not startup_consumed then
                experiment_runtime:recover_startup(command)
                startup_consumed = true
            elseif command then
                experiment_runtime:submit(command)
            end
        end
    end)
end)


re.on_pre_application_entry("UpdateBehavior", function()
    if not is_current_generation() then
        return
    end

    execute_safely(function()
        experiment_runtime:poll_setup()
        experiment_runtime:poll_entry()
    end)
end)


re.on_draw_ui(function()
    if not is_current_generation() then
        return
    end

    if imgui.tree_node("SF6 Lab") then
        local control_changed, control_enabled = imgui.checkbox(
            "Enable scripted input (offline training only)",
            experiment_runtime.enabled
        )
        if control_changed then
            execute_safely(function()
                experiment_runtime:set_enabled(control_enabled)
            end)
        end

        if imgui.button("Stop experiment and release scripted input") then
            execute_safely(function()
                stop_with_diagnostics("ui_stop")
            end)
        end

        local context = experiment_runtime:context()
        imgui.text("Context: " .. (context.offline_training and "offline training" or (context.error or "unknown")))
        imgui.text("Mode: " .. tostring(context.mode) .. " / " .. tostring(context.mode_name))
        imgui.text(
            "Battle/input hooks: " .. tostring(game_adapter.hooks.battle_hook)
                .. " / " .. tostring(game_adapter.hooks.input_hook)
        )
        local active_operation = experiment_runtime.active or experiment_runtime.pending_setup
        imgui.text("Active: " .. (active_operation and active_operation.id or "none"))
        imgui.text("Callback ticks are uncalibrated. Compatibility has not been verified.")
        if last_runtime_error then
            imgui.text("Last error: " .. last_runtime_error)
        end

        if last_publication_error then
            imgui.text("Pending response: " .. last_publication_error)
        end

        imgui.tree_pop()
    end
end)


re.on_script_reset(function()
    if is_current_generation() then
        _G.sf6_lab_shutdown()
    end
end)
