# Lua coding style

[简体中文](../coding-style.md) · English

These conventions cover `mod/`, Lua test doubles, and Lua snippets embedded in Python tests.

## Indentation and layout

- Use four spaces per indent, UTF-8, LF line endings, and a final newline.
- Put spaces around assignment, comparison, and binary operators and after commas. Write a short table as `{ example = example }` and an empty table as `{}`.
- Put each field on its own indented line for tables with three or more fields, nested structures that are hard to scan, or a long line. Short lists of plain values may stay on one line.
- Put one statement on each line. Start a new line after `then` and `do`, and give function bodies their own lines.
- Leave one blank line between functions and between logical steps within a method, such as reading state, calculating a value, applying it, and handling the result. Leave two blank lines between major sections of an entry script, such as imports, initialization, and callback registration.

```lua
local slot_snapshot = {
    slot = slot_index,
    capacity = buffer_capacity,
    inputs = recorded_inputs,
}

if recording_enabled then
    save_recorded_inputs(slot_snapshot)
end
```

The EmmyLuaCodeStyle and LuaLS formatters can use the repository’s `.editorconfig`.

## Naming

Use module names that identify their responsibilities, such as `ExperimentRuntime`, `GameAdapter`, and `BridgeStorage`. Use `snake_case` for instances and methods. Name local variables for what they hold, for example `training_manager`, `record_function`, `slot_snapshot`, and `input_mask`. Be more specific as scope grows. Short names work for loop indices, generic parameters, and parameters with an obvious local purpose.

Name helpers for the operation and its object, such as `require_sdk_value` and `read_optional_value`. Use `is_` or `has_` for predicates, as in `is_valid_input_mask`. Preserve SDK reflection names and JSON field names and explain their meaning in comments.

## EmmyLua and editor setup

Use `---@class`, `---@field`, `---@param`, `---@return`, `---@type`, and `---@generic`. Maintain class and method annotations alongside the implementation. Declare shared structures in `annotations/sf6_lab.lua` and the REFramework API signatures used by this project in `annotations/reframework.lua`. Annotate reflected values with a known concrete type, a nullable type, or `any` as appropriate.

Open SF6-Lab as the editor root. Its `.luarc.json` configures Lua 5.4, module resolution, and the annotations directory. After changes, run the offline tests and use LuaLS to check syntax and annotations.
