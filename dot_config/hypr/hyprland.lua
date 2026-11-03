-- Managed by chezmoi: edit ~/.local/share/chezmoi/dot_config/hypr/hyprland.lua
-- Hyprland 0.57 entrypoint. Replaces hyprland.conf; evaluation order is unchanged:
-- pinned Omarchy defaults, theme, monitors/workspaces, remote state, personal
-- settings and rules, toggle state, Omarchy keymap, personal keymap.
--
-- omarchy-3/ is a converted copy of the pinned Omarchy defaults
-- (f4378f0de5b44d331ee943746a97872b718a6c18, Omarchy 3.8.5). Nothing here
-- loads files from ~/.local/share/omarchy. When the pin moves, diff the old
-- and new .conf sources and port the change by hand.

local generated = require("generated")

local function custom(path)
  return require("~/.config/hypr-custom/" .. path)
end

-- Omarchy defaults
require("omarchy-3.autostart")
generated.theme_file("gum.env.lua", { optional = true })
require("omarchy-3.envs")
require("omarchy-3.looknfeel")
require("omarchy-3.input")

-- Hyprlang registered every named `windowrule { name = ... }` block before all
-- one-line rules, wherever the block appeared. Reserve the names here, in
-- first-definition order, so later definitions keep that precedence.
for _, name in ipairs({
  "jetbrains-focus", "geforce", "moonlight",
  "jetbrains-splash", "jetbrains-popup", "jetbrains-tooltip", "agent-browser",
}) do
  hl.window_rule({ name = name })
end

require("omarchy-3.windows")
generated.theme_file("hyprland.lua")
-- Settings from themes that ship their own hyprland.conf (kanagawa, lumon, retro-82).
generated.theme_overrides()

-- User layer (later wins)
-- DP-1 stays srgb: cm=auto oversaturates SDR desktop apps. HDR gaming switches
-- DP-1 through gaming-mode/hdr-mode instead (~/notes/elden-ring-hdr-pause.md).
require("monitors")
custom("workspaces.lua")
-- Written only by ~/.local/bin/hypr-remote.
generated.state_dir("~/.local/state/hypr-remote/*.lua")
custom("appearance.lua")
custom("input.lua")
custom("envs.lua")
custom("autostart.lua")
custom("windowrules/base.lua")
custom("windowrules/apps.lua")
custom("windowrules/agent-browser.lua")

-- Omarchy toggle state (settings only, no binds).
generated.state_dir("~/.local/state/omarchy/toggles/hypr/*.lua")

-- Keymap: Omarchy's four stock binding modules, then ours.
-- Duplicate binds stack (both fire), so overrides.lua unbinds every combo it
-- redefines. overrides.lua must stay last: it ends with the passthrough submap.
-- After moving the Omarchy pin, run ~/.local/bin/hypr-binds-check.
require("omarchy-3.bindings.media")
require("omarchy-3.bindings.clipboard")
require("omarchy-3.bindings.tiling-v2")
require("omarchy-3.bindings.utilities")
custom("bindings/apps.lua")
custom("bindings/overrides.lua")

-- Generated-state failures are collected above so they cannot abort the keymap.
generated.finish()
