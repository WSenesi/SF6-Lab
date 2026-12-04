-- A test double for command orchestration, deliberately not an SF6 simulation.

---@generic T
---@param value T
---@return T
local function clone(value)
    if type(value) ~= "table" then
        return value
    end

    local result = {}
    for key, entry in pairs(value) do
        result[key] = clone(entry)
    end

    return result
end


local Fake = {}

---@return SF6Lab.TestGame game
---@return SF6Lab.TestStorage store
function Fake.new()
    ---@class SF6Lab.TestGame: SF6Lab.GamePort
    ---@field offline boolean
    ---@field token string
    ---@field p1 integer
    ---@field p2 integer
    ---@field original_p2 integer
    ---@field inputs integer[]
    ---@field releases integer
    ---@field imported integer
    ---@field playing boolean
    ---@field guard integer
    ---@field slots table<integer, SF6Lab.SlotSnapshot>
    ---@field prior_slots table<integer, SF6Lab.SlotSnapshot>?
    ---@field owned boolean?
    ---@field owned_playback boolean?
    ---@field missing_callback boolean?
    ---@field fail_import boolean?
    ---@field character_ids integer[]
    ---@field action_id integer?
    ---@field action_frame_raw number?
    ---@field rl_dir boolean?
    ---@field setup_applies integer
    ---@field setup_check SF6Lab.SetupCheck
    local game = {
        offline = true,
        token = "mock-training-1",
        p1 = 128,
        p2 = 0,
        original_p2 = 0,
        inputs = {},
        releases = 0,
        imported = 0,
        playing = false,
        guard = 0,
        character_ids = { 1, 2 },
        action_id = 0,
        action_frame_raw = 0,
        rl_dir = false,
        setup_applies = 0,
        setup_check = {
            ready = false,
            matched = false,
            p1_preserved = false,
            snapshot = { phase = "transition" },
        },
        slots = {}
    }
    for slot_index = 0, 7 do
        game.slots[slot_index] = {
            slot = slot_index,
            capacity = 10,
            inputs = { 0, 16 },
            frame = 2,
            num = 2,
            valid = true,
            active = slot_index == 1,
            weight = slot_index + 1
        }
    end


    ---@return SF6Lab.Context
    function game:context()
        return {
            offline_training = self.offline,
            token = self.token,
            character_ids = clone(self.character_ids),
            evidence = "mock"
        }
    end

    ---@return SF6Lab.Capabilities
    function game:capabilities()
        return { input_hook = true, battle_hook = true }
    end

    ---@return boolean
    function game:playback_idle()
        return not self.playing
    end


    ---@param value integer
    function game:set_input(value)
        self.owned = true
        self.p2 = value
        self.inputs[#self.inputs + 1] = value
    end

    ---@return boolean
    function game:input_confirmed()
        return not self.missing_callback
    end

    function game:release_input()
        if self.owned then
            self.p2 = self.original_p2
            self.releases = self.releases + 1
            self.owned = false
        end
    end

    ---@return SF6Lab.Sample
    function game:sample()
        return {
            evidence = "mock",
            p1 = { input = self.p1 },
            p2 = {
                input = self.p2,
                action_id = self.action_id,
                action_frame_raw = self.action_frame_raw,
                rl_dir = self.rl_dir,
            },
            data_quality = "complete",
            diagnostics = {},
            input_callbacks = 1
        }
    end


    ---@param slot integer
    ---@return SF6Lab.SlotSnapshot
    function game:export_slot(slot)
        return clone(self.slots[slot])
    end

    ---@param slot integer
    ---@param inputs integer[]
    function game:import_slot(slot, inputs)
        self.imported = self.imported + 1
        self.slots[slot].inputs = clone(inputs)
        if self.fail_import then
            error("mock partial import failure")
        end

        self.slots[slot].frame = #inputs
        self.slots[slot].num = #inputs
        self.slots[slot].valid = true
    end

    ---@param slot integer
    ---@param value SF6Lab.SlotSnapshot
    function game:restore_slot(slot, value)
        self.slots[slot] = clone(value)
    end

    ---@param slot integer
    ---@return table<integer, SF6Lab.SlotSnapshot>
    function game:start_playback(slot)
        local prior_slots = clone(self.slots)
        self.prior_slots = prior_slots
        for slot_index = 0, 7 do
            self.slots[slot_index].active = slot_index == slot
            self.slots[slot_index].weight = slot_index == slot and 1 or 0
        end

        self.playing = true
        self.owned_playback = true
        return clone(prior_slots)
    end

    function game:stop_playback()
        if self.owned_playback then
            self.slots = self.prior_slots
            self.playing = false
            self.owned_playback = false
        end
    end


    ---@return integer
    function game:get_guard()
        return self.guard
    end

    ---@return table<integer, string>
    function game:guard_values()
        return { [0] = "None", [1] = "All" }
    end

    ---@param value integer
    function game:set_guard(value)
        self.guard = value
    end


    ---@param arguments table<string, integer>
    ---@return SF6Lab.SetupPlan
    function game:prepare_setup(arguments)
        return {
            before = { character_ids = clone(self.character_ids), token = self.token },
            desired = clone(arguments),
            requested = clone(arguments),
        }
    end

    ---@param plan SF6Lab.SetupPlan
    function game:apply_setup(plan)
        self.setup_applies = self.setup_applies + 1
    end

    ---@param plan SF6Lab.SetupPlan
    ---@return SF6Lab.SetupCheck
    function game:check_setup(plan)
        return clone(self.setup_check)
    end


    ---@class SF6Lab.TestStorage: SF6Lab.StoragePort
    ---@field responses table<string, SF6Lab.Response>
    ---@field traces table<string, table>
    ---@field backups table<string, table>
    ---@field fail_writes boolean?
    local store = {
        responses = {},
        traces = {},
        backups = {}
    }

    ---@return string[]
    function store:list_response_ids()
        local command_ids = {}
        for command_id in pairs(self.responses) do
            command_ids[#command_ids + 1] = command_id
        end

        table.sort(command_ids)
        return command_ids
    end

    ---@param id string
    ---@return SF6Lab.Response?
    function store:read_response(id)
        return self.responses[id]
    end

    ---@param id string
    ---@param value SF6Lab.Response
    function store:write_response(id, value)
        if self.fail_writes then
            error("mock disk unavailable")
        end

        self.responses[id] = clone(value)
    end

    ---@param id string
    ---@param value table
    ---@return string
    function store:write_trace(id, value)
        self.traces[id] = clone(value)
        self.traces[id].evidence = "mock"
        return "traces/" .. id .. ".json"
    end

    ---@param id string
    ---@param value table
    ---@return string
    function store:write_backup(id, value)
        self.backups[id] = clone(value)
        return "backups/" .. id .. ".json"
    end

    return game, store
end

return Fake
