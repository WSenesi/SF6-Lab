-- REFramework paths are relative to reframework/data. Deployment creates folders.
---@class SF6Lab.Storage: SF6Lab.StoragePort
---@field root string
local BridgeStorage = {}
BridgeStorage.__index = BridgeStorage


---@return SF6Lab.Storage
function BridgeStorage.new()
    return setmetatable({ root = "sf6_lab/" }, BridgeStorage)
end

---@return SF6Lab.Command?
function BridgeStorage:read_command()
    local command_json = fs.read(self.root .. "command.json")
    if not command_json or command_json == "" then
        return nil
    end

    if #command_json > 1048576 then
        error("command.json exceeds 1 MiB")
    end

    return json.load_string(command_json)
end

---@return string[]
function BridgeStorage:list_response_ids()
    local response_ids = {}
    local response_paths = fs.glob([[^sf6_lab[\\/]responses[\\/][A-Za-z0-9_-]+\.json$]])
    for _, response_path in ipairs(response_paths) do
        local command_id = response_path:match("([^/\\]+)%.json$")
        if command_id and #command_id <= 64 then
            response_ids[#response_ids + 1] = command_id
        end
    end

    table.sort(response_ids)
    return response_ids
end

---@param command_id string
---@return SF6Lab.Response?
function BridgeStorage:read_response(command_id)
    local response_json = fs.read(self.root .. "responses/" .. command_id .. ".json")
    if response_json == nil then
        return nil
    end

    -- REFramework also returns an empty string for a missing file.
    -- Keep an existing zero-byte receipt as evidence of an unknown outcome.
    if response_json == "" then
        local response_pattern = [=[^sf6_lab[\\/]responses[\\/]]=] .. command_id .. [[\.json$]]
        if #fs.glob(response_pattern) == 0 then
            return nil
        end
    end

    local parsed, response = pcall(json.load_string, response_json)
    local valid_status = parsed and type(response) == "table"
        and (response.status == "accepted" or response.status == "running"
            or response.status == "completed" or response.status == "failed" or response.status == "unknown")
    if not valid_status or response.schema ~= 1 or response.id ~= command_id then
        -- Preserve the original before replacing an unreadable execution receipt.
        local backup_file = self:write("backups/" .. command_id .. ".response.json", {
            schema = 1,
            id = command_id,
            raw_json = response_json,
            parse_error = not parsed and tostring(response) or "invalid response envelope",
        })
        return {
            schema = 1,
            id = command_id,
            status = "unknown",
            result = { reason = "unreadable_prior_response", backup_file = backup_file },
            error = "unreadable prior response; original result unknown; command will not be replayed",
        }
    end

    return response
end

---@param relative_path string
---@param value table<string, any>
---@return string relative_path
function BridgeStorage:write(relative_path, value)
    if not json.dump_file(self.root .. relative_path, value) then
        error("cannot persist " .. relative_path)
    end

    return relative_path
end

---@param command_id string
---@param response SF6Lab.Response
---@return string relative_path
function BridgeStorage:write_response(command_id, response)
    return self:write("responses/" .. command_id .. ".json", response)
end

---@param command_id string
---@param trace table<string, any>
---@return string relative_path
function BridgeStorage:write_trace(command_id, trace)
    return self:write("traces/" .. command_id .. ".json", trace)
end

---@param command_id string
---@param backup table<string, any>
---@return string relative_path
function BridgeStorage:write_backup(command_id, backup)
    return self:write("backups/" .. command_id .. ".json", backup)
end


return BridgeStorage
