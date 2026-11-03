-- Managed by chezmoi. Application launchers.
--
-- This is our equivalent of Omarchy's ~/.config/hypr/bindings.conf, a user
-- file upstream, so nothing in the default keymap binds these combos and no
-- unbind is needed here. Keep it that way: anything that collides with an
-- Omarchy default belongs in overrides.lua.
--
-- Helper scripts are Omarchy's own (omarchy-cmd-terminal-cwd,
-- omarchy-launch-browser, omarchy-launch-or-focus, omarchy-launch-editor,
-- omarchy-launch-tui); see ~/notes/keybindings-audit-2026-08-12.md.

-- Terminal
hl.bind("SUPER + RETURN", hl.dsp.exec_cmd([[uwsm-app -- xdg-terminal-exec --dir="$(omarchy-cmd-terminal-cwd)"]]), { description = "Terminal" })
hl.bind("SUPER + ALT + RETURN", hl.dsp.exec_cmd([[uwsm-app -- xdg-terminal-exec --dir="$(omarchy-cmd-terminal-cwd)" tmux]]), { description = "Tmux" })

-- Browser
hl.bind("SUPER + SHIFT + B", hl.dsp.exec_cmd("omarchy-launch-browser"), { description = "Browser" })
hl.bind("SUPER + SHIFT + ALT + B", hl.dsp.exec_cmd("omarchy-launch-browser --private"), { description = "Browser (private)" })

-- File manager
hl.bind("SUPER + SHIFT + F", hl.dsp.exec_cmd("uwsm-app -- nautilus --new-window"), { description = "File manager" })
hl.bind("SUPER + ALT + SHIFT + F", hl.dsp.exec_cmd([[uwsm-app -- nautilus --new-window "$(omarchy-cmd-terminal-cwd)"]]), { description = "File manager (cwd)" })

-- Applications
hl.bind("SUPER + SHIFT + M", hl.dsp.exec_cmd("omarchy-launch-or-focus spotify"), { description = "Music" })
hl.bind("SUPER + SHIFT + N", hl.dsp.exec_cmd("omarchy-launch-editor"), { description = "Editor" })
hl.bind("SUPER + SHIFT + D", hl.dsp.exec_cmd("omarchy-launch-tui lazydocker"), { description = "Docker" })
hl.bind("SUPER + SHIFT + S", hl.dsp.exec_cmd([[omarchy-launch-or-focus ^slack$ "uwsm-app -- slack"]]), { description = "Slack" })
hl.bind("SUPER + SHIFT + O", hl.dsp.exec_cmd([[omarchy-launch-or-focus ^obsidian$ "uwsm-app -- obsidian -disable-gpu --enable-wayland-ime"]]), { description = "Obsidian" })
hl.bind("SUPER + SHIFT + W", hl.dsp.exec_cmd("uwsm-app -- typora --enable-wayland-ime"), { description = "Typora" })
hl.bind("SUPER + SHIFT + SLASH", hl.dsp.exec_cmd("uwsm-app -- 1password"), { description = "Passwords" })
hl.bind("SUPER + SHIFT + A", hl.dsp.exec_cmd("uwsm-app -- chatgpt"), { description = "ChatGPT" })
hl.bind("SUPER + SHIFT + CTRL + A", hl.dsp.exec_cmd("uwsm-app -- claude-desktop"), { description = "Claude" })

-- Web apps
hl.bind("SUPER + SHIFT + Y", hl.dsp.exec_cmd([[omarchy-launch-webapp "https://youtube.com/"]]), { description = "YouTube" })

-- Vim anywhere: write in Neovim, paste into the focused window
hl.bind("SUPER + I", hl.dsp.exec_cmd("~/.local/bin/vim-anywhere"), { description = "Vim anywhere" })
