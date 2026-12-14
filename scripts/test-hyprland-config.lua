-- Run a Magma Hyprland Lua config against a mock `hl` API to catch syntax and
-- runtime errors without starting Hyprland:
--   lua scripts/test-hyprland-config.lua <config.lua> [overrides.lua]
local calls = { bind = 0 }
local function ns(name)
  return setmetatable({}, { __index = function(t, k)
    local v = function(...) if name == "hl" and k == "bind" then calls.bind = calls.bind + 1 end; return { dsp = name .. "." .. k } end
    if k == "dsp" or k == "window" or k == "workspace" or k == "group" or k == "cursor" then v = ns(name .. "." .. k) end
    rawset(t, k, v); return v end })
end
hl = ns("hl")
for i = 1, #arg do dofile(arg[i]) end
print("config OK — " .. calls.bind .. " key bindings")
