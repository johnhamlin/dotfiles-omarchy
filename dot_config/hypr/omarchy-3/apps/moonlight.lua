-- Converted from Omarchy f4378f0de5b4:default/hypr/apps/moonlight.conf.
hl.window_rule({
  name = "moonlight",
  match = { class = "com.moonlight_stream.Moonlight" },
  fullscreen = true, -- Hyprlang source: fullscreen = 1
  idle_inhibit = "fullscreen",
})
