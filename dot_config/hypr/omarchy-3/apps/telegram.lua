-- Converted from Omarchy f4378f0de5b4:default/hypr/apps/telegram.conf.
-- Prevent Telegram from stealing focus on new messages
hl.window_rule({ match = { class = "org.telegram.desktop" }, focus_on_activate = false })
