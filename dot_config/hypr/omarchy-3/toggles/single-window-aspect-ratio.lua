-- Converted from Omarchy f4378f0de5b4:default/hypr/toggles/single-window-aspect-ratio.conf.
-- Toggle definition, not loaded directly: the toggle helper copies it into
-- ~/.local/state/omarchy/toggles/hypr/. Data only (see ../../generated.lua).
-- Avoid overly wide single-window layouts on wide screens
return {
  config = {
    layout = { single_window_aspect_ratio = { 1, 1 } },
  },
}
