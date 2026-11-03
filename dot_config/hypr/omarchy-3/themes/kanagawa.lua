-- Converted from Omarchy f4378f0de5b4:themes/kanagawa/hyprland.conf.
-- Theme override, not loaded directly: ~/.config/hypr/generated.lua applies it
-- after the theme template output while kanagawa is the current theme.
-- Data only (see ../../generated.lua).
return {
  config = {
    general = { col = { active_border = "rgb(dcd7ba)" } },
    group = { col = { border_active = "rgb(dcd7ba)" } },
  },
  window_rules = {
    -- Kanagawa backdrop is too strong for detault opacity
    { match = { tag = "terminal" }, opacity = "0.99 0.985" },
  },
}
