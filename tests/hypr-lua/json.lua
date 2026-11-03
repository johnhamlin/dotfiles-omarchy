-- Minimal deterministic JSON encoder for test records.
local M = {}

local function encode_string(s)
  return '"' .. s:gsub('[%c"\\]', function(c)
    local map = { ['"'] = '\\"', ["\\"] = "\\\\", ["\n"] = "\\n", ["\t"] = "\\t", ["\r"] = "\\r" }
    return map[c] or string.format("\\u%04x", c:byte())
  end) .. '"'
end

local function is_array(t)
  local n = 0
  for k in pairs(t) do
    if type(k) ~= "number" or k < 1 or k % 1 ~= 0 then
      return false
    end
    n = n + 1
  end
  for i = 1, n do
    if t[i] == nil then
      return false
    end
  end
  return true
end

function M.encode(v)
  local kind = type(v)
  if kind == "nil" then
    return "null"
  elseif kind == "boolean" then
    return tostring(v)
  elseif kind == "number" then
    if v ~= v or v == math.huge or v == -math.huge then
      error("cannot encode non-finite number")
    end
    if math.type(v) == "integer" then
      return tostring(v)
    end
    return string.format("%.17g", v)
  elseif kind == "string" then
    return encode_string(v)
  elseif kind == "table" then
    if next(v) == nil then
      return "[]"
    end
    if is_array(v) then
      local parts = {}
      for i = 1, #v do
        parts[i] = M.encode(v[i])
      end
      return "[" .. table.concat(parts, ",") .. "]"
    end
    local keys = {}
    for k in pairs(v) do
      keys[#keys + 1] = tostring(k)
    end
    table.sort(keys)
    local parts = {}
    for _, k in ipairs(keys) do
      local value = v[k]
      if value == nil then
        value = v[tonumber(k)]
      end
      parts[#parts + 1] = encode_string(k) .. ":" .. M.encode(value)
    end
    return "{" .. table.concat(parts, ",") .. "}"
  end
  return encode_string("<" .. kind .. ">")
end

return M
