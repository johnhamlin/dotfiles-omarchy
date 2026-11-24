-- Managed by chezmoi. Appearance: border colors deliberately unset; Omarchy's
-- theme accent flows through.
hl.config({
  general = {
    gaps_in = 0,
    gaps_out = 0,
    border_size = 2,
    resize_on_border = false,
    allow_tearing = false,
    layout = "dwindle",
  },
})

hl.config({
  decoration = {
    rounding = 4,
    active_opacity = 1.0,
    inactive_opacity = 1.0,
    fullscreen_opacity = 1.0,
    shadow = {
      enabled = true,
      range = 2,
      render_power = 3,
      color = "rgba(1a1a1aee)",
    },
    blur = {
      enabled = true,
      size = 2,
      passes = 2,
      special = true,
      brightness = 0.60,
      contrast = 0.75,
    },
  },
})

hl.config({
  group = {
    groupbar = {
      font_size = 12,
      font_family = "monospace",
      font_weight_active = "ultraheavy",
      font_weight_inactive = "normal",
      indicator_height = 0,
      indicator_gap = 0,
      height = 22,
      gaps_in = 0,
      gaps_out = 0,
      -- Opaque Tokyo Night backgrounds; group bars have separate opacity from windows.
      col = {
        active = "rgb(32344a)",
        inactive = "rgb(1a1b26)",
        locked_active = "rgb(32344a)",
        locked_inactive = "rgb(1a1b26)",
      },
      gradients = true,
      gradient_rounding = 0,
      gradient_round_only_edges = false,
    },
  },
})

-- Hyprlang source: `enabled = yes, please :)`
hl.config({ animations = { enabled = true } })

hl.curve("easeOutQuint", { type = "bezier", points = { { 0.23, 1 }, { 0.32, 1 } } })
hl.curve("easeInOutCubic", { type = "bezier", points = { { 0.65, 0.05 }, { 0.36, 1 } } })
hl.curve("linear", { type = "bezier", points = { { 0, 0 }, { 1, 1 } } })
hl.curve("almostLinear", { type = "bezier", points = { { 0.5, 0.5 }, { 0.75, 1.0 } } })
hl.curve("quick", { type = "bezier", points = { { 0.15, 0 }, { 0.1, 1 } } })

hl.animation({ leaf = "global", enabled = true, speed = 10, bezier = "default" })
hl.animation({ leaf = "border", enabled = true, speed = 5.39, bezier = "easeOutQuint" })
hl.animation({ leaf = "windows", enabled = true, speed = 4.79, bezier = "easeOutQuint" })
hl.animation({ leaf = "windowsIn", enabled = true, speed = 4.1, bezier = "easeOutQuint", style = "popin 87%" })
hl.animation({ leaf = "windowsOut", enabled = true, speed = 1.49, bezier = "linear", style = "popin 87%" })
hl.animation({ leaf = "fadeIn", enabled = true, speed = 1.73, bezier = "almostLinear" })
hl.animation({ leaf = "fadeOut", enabled = true, speed = 1.46, bezier = "almostLinear" })
hl.animation({ leaf = "fade", enabled = true, speed = 3.03, bezier = "quick" })
hl.animation({ leaf = "layers", enabled = true, speed = 3.81, bezier = "easeOutQuint" })
hl.animation({ leaf = "layersIn", enabled = true, speed = 4, bezier = "easeOutQuint", style = "fade" })
hl.animation({ leaf = "layersOut", enabled = true, speed = 1.5, bezier = "linear", style = "fade" })
hl.animation({ leaf = "fadeLayersIn", enabled = true, speed = 1.79, bezier = "almostLinear" })
hl.animation({ leaf = "fadeLayersOut", enabled = true, speed = 1.39, bezier = "almostLinear" })
-- Hyprlang source: `workspaces, 0, 1, default`
hl.animation({ leaf = "workspaces", enabled = false })
hl.animation({ leaf = "specialWorkspace", enabled = true, speed = 4, bezier = "easeOutQuint", style = "slidevert" })

hl.config({
  dwindle = {
    preserve_split = true,
    force_split = 2,
  },
})

hl.config({
  master = {
    new_status = "slave",
    allow_small_split = true,
  },
})

hl.config({
  misc = {
    disable_hyprland_logo = true,
    disable_splash_rendering = true,
    focus_on_activate = false, -- apps can't steal focus via xdg_activation (Discord pings, etc.)
    anr_missed_pings = 3,
    vrr = 2, -- 0=off, 1=always, 2=fullscreen only
  },
})

-- HDR on DP-1 is switched only by hdr-mode and gaming-mode. The default (1)
-- flips the monitor into HDR whenever a fullscreen window declares an HDR
-- surface, which Electron apps such as T3 Code do for plain desktop UI.
-- ~/notes/nvidia-hyprland-optimization.md
hl.config({
  render = {
    cm_auto_hdr = 0,
  },
})

-- no_hardware_cursors is overridden later by input.lua.
hl.config({
  cursor = {
    no_hardware_cursors = false,
    use_cpu_buffer = true,
    hide_on_key_press = true,
    warp_on_change_workspace = 1,
  },
})

hl.config({
  binds = {
    hide_special_on_workspace_change = true,
  },
})

-- Style Gum confirm to match terminal theme
hl.env("GUM_CONFIRM_PROMPT_FOREGROUND", "6")
hl.env("GUM_CONFIRM_SELECTED_FOREGROUND", "0")
hl.env("GUM_CONFIRM_SELECTED_BACKGROUND", "2")
hl.env("GUM_CONFIRM_UNSELECTED_FOREGROUND", "7")
hl.env("GUM_CONFIRM_UNSELECTED_BACKGROUND", "8")

hl.config({
  xwayland = {
    force_zero_scaling = true,
  },
})

hl.config({
  ecosystem = {
    no_update_news = true,
  },
})
