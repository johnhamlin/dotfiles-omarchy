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

-- misc.vrr = 2 turns VRR on for any fullscreen window, and VRR on the DP-1
-- OLED flickers and shifts gamma on desktop apps. SUPER+F is fullscreen the
-- client is not told about (client state 0), so block VRR there. Client
-- fullscreen (SUPER+CTRL+F, or a game asking for it) keeps VRR.
-- ~/notes/nvidia-hyprland-optimization.md
hl.window_rule({ match = { fullscreen_state_client = 0 }, no_vrr = true })

-- Fix some dragging issues with XWayland
hl.window_rule({
  match = { class = "^$", title = "^$", xwayland = true, float = true, fullscreen = false, pin = false },
  no_focus = true,
})
