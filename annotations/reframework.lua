---@meta
-- Minimal editor signatures for API calls used by this project, not an SDK implementation.
-- Reflected SF6 fields/methods stay dynamic; annotations do not establish build compatibility.

---@class REFramework.ManagedObject
---@field [string] any Dynamic game fields, including native value types and arrays.
local ManagedObject = {}

---@param name string
---@return any
function ManagedObject:get_field(name) end

---@param name string
---@param value any
function ManagedObject:set_field(name, value) end

---@param name string
---@param ... any
---@return any
function ManagedObject:call(name, ...) end

---@return integer
function ManagedObject:get_address() end

---@return REFramework.TypeDefinition
function ManagedObject:get_type_definition() end


---@class REFramework.TypeDefinition
local TypeDefinition = {}

---@return string
function TypeDefinition:get_full_name() end

---@param name string
---@return REFramework.FieldDefinition?
function TypeDefinition:get_field(name) end

---@param name string
---@return any
function TypeDefinition:get_method(name) end

---@return REFramework.FieldDefinition[]
function TypeDefinition:get_fields() end


---@class REFramework.FieldDefinition
local FieldDefinition = {}

---@return boolean
function FieldDefinition:is_static() end

---@param instance REFramework.ManagedObject?
---@return any
function FieldDefinition:get_data(instance) end

---@return string
function FieldDefinition:get_name() end

---@return REFramework.TypeDefinition
function FieldDefinition:get_type() end


---@type table
sdk = {}

---@param name string
---@return REFramework.TypeDefinition?
function sdk.find_type_definition(name) end

---@param name string
---@return REFramework.ManagedObject?
function sdk.get_managed_singleton(name) end

---@param pointer any
---@return REFramework.ManagedObject
function sdk.to_managed_object(pointer) end

---@param pointer any
---@return integer
function sdk.to_int64(pointer) end

---@param value integer
---@return REFramework.ManagedObject
function sdk.create_uint16(value) end

---@param method any
---@param before fun(arguments: table)
---@param after fun(return_value: any): any
function sdk.hook(method, before, after) end


---@type table
re = {}

---@param callback fun()
function re.on_frame(callback) end

---@param name string
---@param callback fun()
function re.on_pre_application_entry(name, callback) end

---@param callback fun()
function re.on_draw_ui(callback) end

---@param callback fun()
function re.on_script_reset(callback) end


---@type table
fs = {}

---@param path string Relative to reframework/data.
---@return string?
function fs.read(path) end

---@param pattern string Regular expression matching paths relative to reframework/data.
---@return string[]
function fs.glob(pattern) end

---@type table
json = {}

---@param source string
---@return any
function json.load_string(source) end

---@param path string Relative to reframework/data.
---@param value any
---@return boolean
function json.dump_file(path, value) end

---@type table
thread = {}

---@return table
function thread.get_hook_storage() end

---@type table
log = {}

---@param message string
function log.error(message) end


---@type table
imgui = {}

---@param label string
---@return boolean
function imgui.tree_node(label) end

function imgui.tree_pop() end

---@param label string
---@param value boolean
---@return boolean changed
---@return boolean value
function imgui.checkbox(label, value) end

---@param label string
---@return boolean
function imgui.button(label) end

---@param message string
function imgui.text(message) end
