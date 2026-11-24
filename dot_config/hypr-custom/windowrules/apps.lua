-- Managed by chezmoi.
-- Named rules (name = ...) extend the rule of the same name registered earlier;
-- hyprland.lua reserves their positions ahead of all unnamed rules.

-- 1Password
hl.window_rule({ match = { class = [[^(1[pP]assword|com\.onepassword\.OnePassword)$]] }, no_screen_share = true })
hl.window_rule({ match = { class = [[^(1[pP]assword|com\.onepassword\.OnePassword)$]] }, tag = "+floating-window" })

-- Bitwarden
hl.window_rule({ match = { class = "^(Bitwarden)$" }, no_screen_share = true })
hl.window_rule({ match = { class = "^(Bitwarden)$" }, tag = "+floating-window" })
hl.window_rule({ match = { class = "chrome-nngceckbapebfimnlniiiahkandclblb-Default" }, no_screen_share = true })
hl.window_rule({ match = { class = "chrome-nngceckbapebfimnlniiiahkandclblb-Default" }, tag = "+floating-window" })

-- Browsers
hl.window_rule({ match = { class = "^([vV]ivaldi.*)$" }, no_vrr = true })
hl.window_rule({ match = { class = "((google-)?[cC]hrom(e|ium)|[bB]rave-browser|[mM]icrosoft-edge|[vV]ivaldi.*|helium)" }, tag = "+chromium-based-browser" })
hl.window_rule({ match = { class = "([fF]irefox|zen|librewolf)" }, tag = "+firefox-based-browser" })
hl.window_rule({ match = { tag = "chromium-based-browser" }, tag = "-default-opacity" })
hl.window_rule({ match = { tag = "firefox-based-browser" }, tag = "-default-opacity" })
hl.window_rule({ match = { class = "(chrome-youtube.com__-Default|chrome-app.zoom.us__wc_home-Default)" }, tag = "-chromium-based-browser" })
hl.window_rule({ match = { class = "(chrome-youtube.com__-Default|chrome-app.zoom.us__wc_home-Default)" }, tag = "-default-opacity" })
hl.window_rule({ match = { tag = "chromium-based-browser" }, tile = true })
hl.window_rule({ match = { tag = "chromium-based-browser" }, opacity = "1.0 override 0.97 override" })
hl.window_rule({ match = { tag = "firefox-based-browser" }, opacity = "1.0 override 0.97 override" })

-- DaVinci Resolve
hl.window_rule({ match = { class = ".*[Rr]esolve.*", float = true }, stay_focused = true })

-- DOOM Eternal — pin to DP-1 (HDR monitor); workspace 2 is on DP-1
hl.window_rule({ match = { class = "steam_app_782330" }, monitor = "DP-1" })
hl.window_rule({ match = { class = "steam_app_782330" }, idle_inhibit = "fullscreen" })

-- T3 Code declares an HDR surface for plain desktop UI, so auto-HDR
-- (render.cm_auto_hdr, default on) flipped DP-1 into HDR whenever it was
-- fullscreen. ~/notes/nvidia-hyprland-optimization.md
hl.window_rule({ match = { class = [[^com\.t3tools\.T3Code$]] }, no_auto_hdr = true })

-- Teams — Electron app prone to focus-stealing on notifications
hl.window_rule({ match = { class = "teams-for-linux" }, focus_on_activate = false })
hl.window_rule({ match = { class = "teams-for-linux" }, no_initial_focus = true })

-- GeForce NOW
hl.window_rule({
  name = "geforce",
  match = { class = "GeForceNOW" },
  idle_inhibit = "fullscreen",
})

-- Hyprshot
hl.layer_rule({ match = { namespace = "selection" }, no_anim = true })

-- JetBrains
hl.window_rule({
  name = "jetbrains-splash",
  match = { class = "^(jetbrains-.*)$", title = "^(splash)$", float = true },
  tag = "+jetbrains-splash",
  center = true,
  no_focus = true,
  border_size = 0,
})

hl.window_rule({
  name = "jetbrains-popup",
  match = { class = "^(jetbrains-.*)", title = "^(| )$", float = true },
  tag = "+jetbrains",
  center = true,
  stay_focused = true,
  border_size = 0,
  min_size = "(monitor_w*0.5) (monitor_h*0.5)",
})

hl.window_rule({
  name = "jetbrains-tooltip",
  match = { class = "^(jetbrains-.*)$", title = "^(win.*)$", float = true },
  no_initial_focus = true,
})

hl.window_rule({
  name = "jetbrains-focus",
  no_follow_mouse = true,
  match = { class = "^(jetbrains-.*)$" },
})

-- LocalSend
hl.window_rule({ match = { class = "(Share|localsend)" }, float = true })
hl.window_rule({ match = { class = "(Share|localsend)" }, center = true })
hl.window_rule({ match = { class = "localsend" }, size = "1100 700" })

-- Moonlight
hl.window_rule({
  name = "moonlight",
  match = { class = "com.moonlight_stream.Moonlight" },
  fullscreen = true, -- Hyprlang source: fullscreen = 1
  idle_inhibit = "fullscreen",
  no_vrr = true,
})

-- Picture-in-Picture
hl.window_rule({ match = { title = "(Picture.?in.?[Pp]icture)" }, tag = "+pip" })
hl.window_rule({ match = { tag = "pip" }, tag = "-default-opacity" })
hl.window_rule({ match = { tag = "pip" }, float = true })
hl.window_rule({ match = { tag = "pip" }, pin = true })
hl.window_rule({ match = { tag = "pip" }, size = "600 338" })
hl.window_rule({ match = { tag = "pip" }, keep_aspect_ratio = true })
hl.window_rule({ match = { tag = "pip" }, border_size = 0 })
hl.window_rule({ match = { tag = "pip" }, opacity = "1 override 1 override" })
hl.window_rule({ match = { tag = "pip" }, move = "(monitor_w-window_w-40) (monitor_h*0.04)" })

-- QEMU
hl.window_rule({ match = { class = "qemu" }, tag = "-default-opacity" })
hl.window_rule({ match = { class = "qemu" }, opacity = "1 override 1 override" })

-- Remmina / xfreerdp (full-desktop sessions)
hl.window_rule({ match = { class = "(org.remmina.Remmina|xfreerdp)" }, tag = "-default-opacity" })
hl.window_rule({ match = { class = "(org.remmina.Remmina|xfreerdp)" }, opacity = "1 override 1 override" })
hl.window_rule({ match = { class = "(org.remmina.Remmina|xfreerdp)" }, no_vrr = true })

-- RetroArch
hl.window_rule({ match = { class = "com.libretro.RetroArch" }, fullscreen = true })
hl.window_rule({ match = { class = "com.libretro.RetroArch" }, tag = "-default-opacity" })
hl.window_rule({ match = { class = "com.libretro.RetroArch" }, opacity = "1 override 1 override" })
hl.window_rule({ match = { class = "com.libretro.RetroArch" }, idle_inhibit = "fullscreen" })

-- Steam
hl.window_rule({ match = { class = "steam" }, float = true })
hl.window_rule({ match = { class = "steam", title = "Steam" }, center = true })
hl.window_rule({ match = { class = "steam.*" }, tag = "-default-opacity" })
hl.window_rule({ match = { class = "steam.*" }, opacity = "1 override 1 override" })
hl.window_rule({ match = { class = "steam", title = "Steam" }, size = "1100 700" })
hl.window_rule({ match = { class = "steam", title = "Friends List" }, size = "460 800" })
hl.window_rule({ match = { class = "steam" }, idle_inhibit = "fullscreen" })

-- Games keep VRR in either fullscreen kind. Proton names every game window
-- steam_app_<appid> (Steam, Heroic and Lutris through umu too), and nested
-- gamescope is "gamescope". This overrides the SUPER+F no_vrr rule in base.lua.
hl.window_rule({ match = { class = "^(steam_app_.*|gamescope)$" }, no_vrr = false })

-- Floating windows
hl.window_rule({ match = { tag = "floating-window" }, float = true })
hl.window_rule({ match = { tag = "floating-window" }, center = true })
hl.window_rule({ match = { tag = "floating-window" }, size = "875 600" })
hl.window_rule({ match = { class = "(org.gnome.NautilusPreviewer|org.gnome.Evince|com.gabm.satty|TUI.float|imv|mpv)" }, tag = "+floating-window" })
hl.window_rule({ match = { class = "(xdg-desktop-portal-gtk|sublime_text|DesktopEditors|org.gnome.Nautilus)", title = "^(Open.*Files?|Open [F|f]older.*|Save.*Files?|Save.*As|Save|All Files|.*wants to [open|save].*|[C|c]hoose.*)" }, tag = "+floating-window" })
hl.window_rule({ match = { class = "org.gnome.Calculator" }, float = true })

-- No transparency on media windows
hl.window_rule({ match = { class = "^(zoom|vlc|mpv|org.kde.kdenlive|com.obsproject.Studio|com.github.PintaProject.Pinta|imv|org.gnome.NautilusPreviewer)$" }, tag = "-default-opacity" })
hl.window_rule({ match = { class = "^(zoom|vlc|mpv|org.kde.kdenlive|com.obsproject.Studio|com.github.PintaProject.Pinta|imv|org.gnome.NautilusPreviewer)$" }, opacity = "1 override 1 override" })

-- Telegram
hl.window_rule({ match = { class = "org.telegram.desktop" }, focus_on_activate = false })

-- Terminals
hl.window_rule({ match = { class = "(Alacritty|kitty|com.mitchellh.ghostty)" }, tag = "+terminal" })
hl.window_rule({ match = { tag = "terminal" }, tag = "-default-opacity" })
hl.window_rule({ match = { tag = "terminal" }, opacity = "1.0 override 0.97 override" })

-- Webcam overlay
hl.window_rule({ match = { title = "WebcamOverlay" }, float = true })
hl.window_rule({ match = { title = "WebcamOverlay" }, pin = true })
hl.window_rule({ match = { title = "WebcamOverlay" }, no_initial_focus = true })
hl.window_rule({ match = { title = "WebcamOverlay" }, no_dim = true })
hl.window_rule({ match = { title = "WebcamOverlay" }, move = "(monitor_w-window_w-40) (monitor_h-window_h-40)" })

-- Thunderbird — float dialog/popup windows
hl.window_rule({ match = { class = ".*Thunderbird", title = "^(Write|Reply|Forward|Edit|Edit Item|Address Book|Calendar Reminders|Reminder|Event|Task|Print|Search Messages|About Mozilla Thunderbird|Create New Calendar|Edit Calendar|Import)" }, float = true })
hl.window_rule({ match = { class = ".*Thunderbird", title = "^Calendar Reminders" }, size = "500 400" })
hl.window_rule({ match = { class = ".*Thunderbird", title = "^Calendar Reminders" }, center = true })
hl.window_rule({ match = { class = ".*Thunderbird", title = "^(Write|Reply|Forward|Edit Item)" }, size = "900 700" })
hl.window_rule({ match = { class = ".*Thunderbird", title = "^(Write|Reply|Forward|Edit Item)" }, center = true })
hl.window_rule({ match = { class = ".*Thunderbird" }, tag = "-default-opacity" })
hl.window_rule({ match = { class = ".*Thunderbird" }, opacity = "1.0 override 0.97 override" })

-- Apply default opacity (after apps have opted out via tag -default-opacity)
hl.window_rule({ match = { tag = "default-opacity" }, opacity = "1.0 override 0.97 override" })

-- Vim anywhere popup
hl.window_rule({ match = { class = "^(vim-anywhere)$" }, float = true })
hl.window_rule({ match = { class = "^(vim-anywhere)$" }, size = "900 500" })
hl.window_rule({ match = { class = "^(vim-anywhere)$" }, center = true })
