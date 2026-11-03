-- Converted from Omarchy f4378f0de5b4:default/hypr/apps/jetbrains.conf.
-- Disable mouse focus (see https://github.com/basecamp/omarchy/pull/5183#issuecomment-4189299971)
hl.window_rule({
  name = "jetbrains-focus",
  no_follow_mouse = true,
  match = { class = "^(jetbrains-.*)$" },
})
