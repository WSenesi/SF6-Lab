local Core = require("sf6_lab.core")
local Fake = require("fake_game")

local game, store = Fake.new()
---@type SF6Lab.ExperimentRuntime
local core = Core.new(game, store)
core:set_enabled(true)


---@type SF6Lab.Command
local command = demo_command or {
    schema = 1,
    id = "demo_p2_sequence",
    op = "sequence",
    args = {
        steps = {
            { mask = 16, frames = 2 },
            { mask = 0, frames = 2 }
        },
        metadata = {
            evidence = "mock",
            purpose = "Lua protocol and scheduling smoke test; no SF6 mechanics"
        }
    }
}
core:submit(command)

for _ = 1, 3600 do
    if not core.active then
        break
    end

    core:before_tick()
    core:after_tick()
end


return {
    responses = store.responses,
    traces = store.traces,
    p1_unchanged = game.p1 == 128,
    input_released = game.p2 == 0,
    evidence = "mock",
    lua_core_executed = true
}
