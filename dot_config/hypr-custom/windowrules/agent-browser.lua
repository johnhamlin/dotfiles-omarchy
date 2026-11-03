-- Managed by chezmoi.
-- Only explicitly marked, separately launched agent browsers.
-- The launcher uses google-chrome-agent; retain isolation for earlier Vivaldi test windows.
-- Do not match personal vivaldi-stable / google-chrome windows.
-- Like Hyprlang, this named rule is evaluated before every unnamed rule (see
-- hyprland.lua), so the final default-opacity rule in windowrules/apps.lua
-- still sets inactive opacity to 0.97, as it did on 0.56.
hl.window_rule({
  name = "agent-browser",
  match = { class = "^(vivaldi-agent|google-chrome-agent)$" },
  workspace = "name:agent silent",
  no_initial_focus = true,
  focus_on_activate = false,
  opacity = "1.0 override 1.0 override",
})
