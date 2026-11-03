-- Managed by chezmoi. Autostart additions only; omarchy-3/autostart.lua starts
-- hypridle, mako, waybar, fcitx5, swaybg, polkit-gnome and import-environment.
-- swayosd runs as a systemd user service (swayosd-server.service).
hl.on("hyprland.start", function()
  -- Prevent systemd-logind from intercepting the power button so Hyprland can handle it
  hl.exec_cmd([[systemd-inhibit --what=handle-power-key --who="Hyprland" --why="Power menu keybind" --mode=block sleep infinity]])

  -- Remove stale remote rules after a new compositor starts; no old window focus.
  hl.exec_cmd("~/.local/bin/hypr-remote startup")

  hl.exec_cmd("~/.local/bin/agent-browser")
end)
