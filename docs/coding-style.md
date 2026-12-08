# Lua 编写规范

简体中文 · [English](en/coding-style.md)

适用于本项目的 `mod/`、Lua 测试替身及 Python 测试中的 Lua 片段。

## 缩进与布局

- 使用 4 个空格缩进、UTF-8 与 LF 换行，文件末尾保留换行。
- 赋值、比较和二元运算符两侧加空格，逗号后加空格。非空短 table 写作 `{ example = example }`，空 table 写作 `{}`。
- 3 项及以上字段、嵌套影响阅读或超出可读行长的 table 展开，每个键值对独立一行；小型纯值列表可保留单行。
- `if`、循环和函数体分行书写，`then` / `do` 后换行，每行表达一个语句。
- 相邻函数之间空一行。脚本入口中的依赖加载、实例初始化、回调注册等大模块之间空两行。
- 方法内按读取、计算、变更、结果处理等实际逻辑分组，组间空一行。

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

基础格式由 `.editorconfig` 配置，EmmyLuaCodeStyle / LuaLS 格式化器可直接使用。

## 命名

- 模块变量表达职责，例如 `ExperimentRuntime`、`GameAdapter`、`BridgeStorage`；实例和方法使用 `snake_case`。
- 局部变量写出对象或结果的用途，例如 `training_manager`、`record_function`、`slot_snapshot`、`input_mask`；作用域越长，名称越应具体。
- 辅助方法说明动作及对象，例如 `require_sdk_value`、`read_optional_value`、`is_valid_input_mask`；布尔判断用 `is_` / `has_` 等表达含义。
- 短循环索引、泛型参数以及作用域明确的参数可以使用简短名称。
- SDK 反射名和 JSON 协议字段沿用原名，用注释解释含义。

## EmmyLua 与编辑器

采用 EmmyLua / LuaLS 支持的 `---@class`、`---@field`、`---@param`、`---@return`、`---@type`、`---@generic` 注释。

- 类声明和方法注释随实现维护；跨模块数据结构放在 `annotations/sf6_lab.lua`。
- `annotations/reframework.lua` 描述项目使用的 REFramework API 签名。动态反射结果按实际可知信息标注为具体类型、可空类型或 `any`。
- `.luarc.json` 配置 LuaLS 的 Lua 5.4 运行版本、模块解析和注解目录。
- 编辑器以 SF6-Lab 为项目根加载配置，类型声明集中在 `annotations/`。

完成修改后运行现有离线测试，并用 LuaLS 检查语法与注解。
