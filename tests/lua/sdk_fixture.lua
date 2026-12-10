-- Minimal SDK double to exercise adapter safety, not a model of SF6 combat.

---@class SF6Lab.TestSdkEnvironment
---@field p1 SF6Lab.TestSdkObject
---@field p2 SF6Lab.TestSdkObject
---@field rule SF6Lab.TestSdkObject
---@field network SF6Lab.TestSdkObject
---@field tm SF6Lab.TestSdkObject
---@field pause SF6Lab.TestSdkObject
---@field flow SF6Lab.TestSdkObject

local Fixture = {}

---@return SF6Lab.GameAdapter game
---@return SF6Lab.TestSdkEnvironment environment
function Fixture.new()
    local next_address = 100

    ---@param fields table<string, any>?
    ---@param name string?
    ---@param enum_fields table<string, table<integer, string>>?
    ---@return SF6Lab.TestSdkObject
    local function object(fields, name, enum_fields)
        next_address = next_address + 1
        ---@class SF6Lab.TestSdkObject: REFramework.ManagedObject
        ---@field fields table<string, any>
        ---@field writes table[]
        ---@field addr integer
        ---@field fail_field string?
        local instance = {
            fields = fields or {},
            writes = {},
            addr = next_address
        }

        ---@param key string
        ---@return any
        function instance:get_field(key)
            return self.fields[key]
        end

        ---@param key string
        ---@param value any
        function instance:set_field(key, value)
            if self.fail_field == key then
                error("mock SDK write failure")
            end

            self.writes[#self.writes + 1] = { key = key, value = value }
            self.fields[key] = value
        end

        ---@return integer
        function instance:get_address()
            return self.addr
        end

        ---@return table
        function instance:get_type_definition()
            local type_definition = {}

            ---@return string
            function type_definition:get_full_name()
                return name or "Mock.Type"
            end

            ---@param key string
            ---@return table?
            function type_definition:get_field(key)
                if instance.fields[key] == nil then
                    return nil
                end

                return {
                    get_data = function()
                        return instance.fields[key]
                    end,
                    get_type = function()
                        return {
                            get_fields = function()
                                local fields = {}
                                for value, label in pairs((enum_fields or {})[key] or {}) do
                                    fields[#fields + 1] = {
                                        is_static = function()
                                            return true
                                        end,
                                        get_name = function()
                                            return label
                                        end,
                                        get_data = function()
                                            return value
                                        end
                                    }
                                end

                                return fields
                            end
                        }
                    end
                }
            end

            return type_definition
        end

        return instance
    end

    ---@param items table[]
    ---@return table
    local function list(items)
        local collection = {}

        ---@param name string
        ---@param index integer?
        ---@return any
        function collection:call(name, index)
            if name == "get_Count" or name == "get_Length" then
                return #items
            end

            if name == "get_Item" or name == "GetValue" then
                return items[index + 1]
            end

            error("unexpected list method " .. name)
        end

        return collection
    end


    local p1 = object({ pl_input_new = 128, pl_sw_new = 128 }, "Mock.Player")
    local p2 = object({ pl_input_new = 0, pl_sw_new = 0 }, "Mock.Player")
    local rule = object({ GameMode = 1 }, "Mock.Rule", {
        GameMode = {
            [0] = "NONE",
            [1] = "Training",
            [2] = "Arcade",
            [18] = "OnlineTraining"
        }
    })
    local network = object({
        ["<Session>k__BackingField"] = object({
            ["<FGBattle>k__BackingField"] = object({ ["<BattleRule>k__BackingField"] = rule })
        })
    })
    local widget = object({}, "app.training.TrainingWidget")
    local training_manager = object({
        _tData = object({
            SelectMenu = object({
                PlayerDatas = {
                    [0] = object({ InputType = 0 }),
                    [1] = object({ InputType = 1 }),
                },
            }),
            ParameterSetting = {},
            GuardSetting = {}
        }),
        _IsReqRefresh = false,
        _IsSetuped = true,
        _ViewUIWigetDict = object({ _entries = list({ object({ value = list({ widget }) }) }) })
    }, "Mock.TrainingManager")
    local pause = object({ _CurrentPauseTypeBit = 64 }, "Mock.Pause")
    local flow = object({
        m_flow_work = object({
            IsTransitioning = false,
            _FlowMap = object({ IsReloadAsset = false }, "app.battle.TrainingFlowMap"),
        }),
    }, "Mock.FlowManager")


    local battle_type = {
        get_field = function(_, name)
            if name == "Team" then
                return { get_data = function()
                    return { mcTeam = { [0] = { mSuperGauge = 123 }, [1] = { mSuperGauge = 456 } } }
                end }
            end
            if name == "Player" then
                return {
                    get_data = function()
                        return { mcPlayer = { [0] = p1, [1] = p2 } }
                    end
                }
            end
        end
    }
    sdk = {
        find_type_definition = function(name)
            if name == "gBattle" then
                return battle_type
            end
        end,
        get_managed_singleton = function(name)
            return ({
                ["app.training.TrainingManager"] = training_manager,
                ["app.network.NetworkManager"] = network,
                ["app.PauseManager"] = pause,
                ["app.bFlowManager"] = flow,
            })[name]
        end
    }

    package.loaded["sf6_lab.game"] = nil -- Enum descriptors are scoped to a script generation.
    local GameAdapter = require("sf6_lab.game")
    local game = GameAdapter.new()
    game.character_ids = { 1, 2 }

    ---@return boolean
    function game:playback_idle()
        return true
    end

    return game, {
        p1 = p1,
        p2 = p2,
        rule = rule,
        network = network,
        tm = training_manager,
        flow = flow,
        pause = pause
    }
end

return Fixture
