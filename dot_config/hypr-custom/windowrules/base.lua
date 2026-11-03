-- Managed by chezmoi.

-- Suppress maximize for all windows
hl.window_rule({ match = { class = ".*" }, suppress_event = "maximize" })

-- Tag all windows for default opacity (apps can opt out with -default-opacity)
hl.window_rule({ match = { class = ".*" }, tag = "+default-opacity" })

-- Overrides Omarchy's default translucency. The final default-opacity rule in
-- windowrules/apps.lua later sets inactive windows to 0.97.
hl.window_rule({ match = { tag = "default-opacity" }, opacity = "1.0 1.0" })

-- The Hyprlang file also had `windowrule = fullscreen 2 0` with no match
-- field. A rule without a match never applies (CWindowRule::canMatch in
-- 0.56.2 and 0.57.0), so it had no effect and is not carried over.

-- Fix some dragging issues with XWayland
hl.window_rule({
  match = { class = "^$", title = "^$", xwayland = true, float = true, fullscreen = false, pin = false },
  no_focus = true,
})
