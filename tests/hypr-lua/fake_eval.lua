-- Test-only Lua side of the fake hyprctl. Evaluates what a helper sends to
-- Hyprland 0.57 the way the compositor does, but against a strict recording
-- stand-in for `hl`, and prints the requested actions as JSON for the Python
-- fake to apply to its desktop model.
--
--   lua fake_eval.lua dispatch EXPR   -- like `return hl.dispatch(EXPR)`
--   lua fake_eval.lua eval CHUNK      -- like `hyprctl eval CHUNK`
--   lua fake_eval.lua data FILE       -- a generated state file (generated.lua contract)
--
-- Payloads run with no globals except this `hl`: no os, io, require or load.
-- Field names follow src/config/lua/bindings/*.cpp at v0.57.0 (0aa6745f). The
-- real compositor ignores unknown dispatcher fields; this fake rejects them.
-- Exit 0 prints a JSON array of actions; exit 3 prints "error: ..." (the shape
-- of a Hyprland eval error reply).
local here = arg[0]:match("^(.*)/[^/]*$") or "."
local json = dofile(here .. "/json.lua")

local function set_of(list)
  local s = {}
  for _, v in ipairs(list) do
    s[v] = true
  end
  return s
end

local SELECTOR = "string"
local DSP = {
  ["focus"] = { direction = "string", monitor = SELECTOR, workspace = SELECTOR, on_current_monitor = "boolean",
    window = SELECTOR, urgent_or_last = "boolean", last = "boolean" },
  ["workspace.move"] = { monitor = SELECTOR, workspace = SELECTOR, required = { "monitor" } },
  ["window.close"] = { window = SELECTOR },
  ["window.float"] = { action = "string", window = SELECTOR },
  ["window.pin"] = { action = "string", window = SELECTOR },
  ["window.tag"] = { tag = "string", window = SELECTOR, required = { "tag" } },
  ["window.resize"] = { x = "number", y = "number", relative = "boolean", window = SELECTOR },
  ["window.move"] = { x = "number", y = "number", relative = "boolean", window = SELECTOR },
  ["window.center"] = { window = SELECTOR },
  ["window.alter_zorder"] = { mode = "string", window = SELECTOR, required = { "mode" } },
  ["window.set_prop"] = { prop = "string", value = "string", window = SELECTOR, required = { "prop", "value" } },
  ["dpms"] = { action = "string", monitor = SELECTOR },
  ["send_shortcut"] = { mods = "string", key = "string", window = SELECTOR, required = { "mods", "key" } },
}
-- parseToggleStr: any other string silently becomes "toggle" in 0.57.
local TOGGLE_ACTIONS = set_of({ "toggle", "enable", "disable", "on", "off" })

-- Effects accepted by exec_cmd rule tables (window rule effects).
local EXEC_RULES = set_of({
  "float", "tile", "fullscreen", "maximize", "center", "pseudo", "no_initial_focus", "pin", "move", "size",
  "monitor", "workspace", "group", "suppress_event", "opacity", "tag", "focus_on_activate", "no_focus",
})
local MONITOR_FIELDS = set_of({
  "output", "mode", "position", "scale", "reserved", "reserved_area", "disabled", "transform", "mirror", "bitdepth",
  "cm", "sdr_eotf", "sdrbrightness", "sdrsaturation", "vrr", "icc", "supports_wide_color", "supports_hdr",
  "sdr_min_luminance", "sdr_max_luminance", "min_luminance", "max_luminance", "max_avg_luminance",
})
local WORKSPACE_FIELDS = set_of({
  "workspace", "enabled", "monitor", "default", "persistent", "gaps_in", "gaps_out", "float_gaps", "border_size",
  "no_border", "no_rounding", "decorate", "no_shadow", "on_created_empty", "default_name", "layout", "animation", "layout_opts",
})
local DEVICE_FIELDS = set_of({ "name", "enabled", "natural_scroll", "sensitivity", "tap_to_click", "left_handed", "kb_layout" })
local DATA_SECTIONS = set_of({ "env", "config", "window_rules", "layer_rules", "workspace_rules", "monitors", "devices" })

local actions = {}
local dispatchers = setmetatable({}, { __mode = "k" })

local function fail(msg)
  error(msg, 0)
end

local function check_fields(where, tbl, schema)
  if type(tbl) ~= "table" then
    fail(where .. ": expected a table")
  end
  for k, v in pairs(tbl) do
    if k == "required" or schema[k] == nil then
      fail(where .. ": unknown field '" .. tostring(k) .. "'")
    end
    if schema[k] ~= nil and schema[k] ~= true and type(v) ~= schema[k] then
      fail(where .. ": field '" .. k .. "' must be " .. schema[k])
    end
  end
  for _, k in ipairs(schema.required or {}) do
    if tbl[k] == nil then
      fail(where .. ": '" .. k .. "' is required")
    end
  end
end

local function check_set(where, tbl, allowed)
  if type(tbl) ~= "table" then
    fail(where .. ": expected a table")
  end
  for k, v in pairs(tbl) do
    if not allowed[k] then
      fail(where .. ": unknown field '" .. tostring(k) .. "'")
    end
    local t = type(v)
    if t ~= "string" and t ~= "number" and t ~= "boolean" and t ~= "table" then
      fail(where .. ": field '" .. tostring(k) .. "' has unsupported type " .. t)
    end
  end
end

local function make(name, args)
  local d = { name = name, args = args }
  dispatchers[d] = true
  return d
end

local function factory(name)
  return function(args, extra)
    if extra ~= nil then
      fail("hl.dsp." .. name .. ": expected at most 1 argument")
    end
    args = args or {}
    check_fields("hl.dsp." .. name, args, DSP[name])
    if args.action ~= nil and not TOGGLE_ACTIONS[args.action] then
      fail("hl.dsp." .. name .. ": invalid action '" .. args.action .. "'")
    end
    return make(name, args)
  end
end

local hl = { dsp = { window = {}, workspace = {} } }
for name in pairs(DSP) do
  local ns, leaf = name:match("^(%a+)%.([%a_]+)$")
  if ns then
    hl.dsp[ns][leaf] = factory(name)
  else
    hl.dsp[name] = factory(name)
  end
end
hl.dsp.exec_cmd = function(cmd, rules)
  if type(cmd) ~= "string" or cmd == "" then
    fail("hl.dsp.exec_cmd: expected a command string")
  end
  if rules ~= nil then
    check_set("hl.dsp.exec_cmd rules", rules, EXEC_RULES)
  end
  return make("exec_cmd", { cmd = cmd, rules = rules })
end

function hl.dispatch(d)
  if type(d) ~= "table" or not dispatchers[d] then
    fail("hl.dispatch: expected a dispatcher (e.g. hl.dsp.window.close()) or a lua function")
  end
  actions[#actions + 1] = { kind = "dispatch", name = d.name, args = d.args }
  return { ok = true }
end

function hl.monitor(spec)
  check_set("hl.monitor", spec, MONITOR_FIELDS)
  if type(spec.output) ~= "string" then
    fail("hl.monitor: 'output' field is required and must be a string")
  end
  actions[#actions + 1] = { kind = "monitor", args = spec }
end

function hl.workspace_rule(spec)
  check_set("hl.workspace_rule", spec, WORKSPACE_FIELDS)
  if type(spec.workspace) ~= "string" then
    fail("hl.workspace_rule: 'workspace' field is required and must be a string")
  end
  actions[#actions + 1] = { kind = "workspace_rule", args = spec }
end

function hl.device(spec)
  check_set("hl.device", spec, DEVICE_FIELDS)
  if type(spec.name) ~= "string" then
    fail("hl.device: 'name' field is required and must be a string")
  end
  actions[#actions + 1] = { kind = "device", args = spec }
end

function hl.config(tbl)
  if type(tbl) ~= "table" then
    fail("hl.config: expected a table")
  end
  actions[#actions + 1] = { kind = "config", args = tbl }
end

local function check_data(value, where, depth)
  local t = type(value)
  if t == "string" or t == "number" or t == "boolean" then
    return
  end
  if t ~= "table" or depth > 8 then
    fail(where .. ": only strings, numbers, booleans and tables are allowed")
  end
  for k, v in pairs(value) do
    check_data(k, where, depth + 1)
    check_data(v, where .. "." .. tostring(k), depth + 1)
  end
end

local mode, payload = arg[1], arg[2]
local ok, err = pcall(function()
  if mode == "dispatch" or mode == "eval" then
    local code = mode == "dispatch" and ("return hl.dispatch(" .. payload .. ")") or payload
    local chunk, load_err = load(code, "=hyprctl " .. mode, "t", { hl = hl })
    if not chunk then
      fail(load_err)
    end
    chunk()
  elseif mode == "data" then
    local chunk, load_err = loadfile(payload, "t", {})
    if not chunk then
      fail(load_err)
    end
    local data = chunk()
    if type(data) ~= "table" then
      fail(payload .. ": must return a data table")
    end
    for k in pairs(data) do
      if not DATA_SECTIONS[k] then
        fail(payload .. ": unsupported section '" .. tostring(k) .. "'")
      end
    end
    check_data(data, payload, 0)
    for _, rule in ipairs(data.workspace_rules or {}) do
      hl.workspace_rule(rule)
    end
    for _, spec in ipairs(data.monitors or {}) do
      hl.monitor(spec)
    end
    for _, spec in ipairs(data.devices or {}) do
      hl.device(spec)
    end
    if data.config then
      hl.config(data.config)
    end
  else
    fail("usage: fake_eval.lua dispatch|eval|data PAYLOAD")
  end
end)
if not ok then
  io.write("error: ", tostring(err), "\n")
  os.exit(3)
end
io.write(json.encode(actions), "\n")
