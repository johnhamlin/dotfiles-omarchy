-- Managed by chezmoi: edit ~/.local/share/chezmoi/dot_config/hypr/dispatch-compat.lua
-- Hyprlang dispatchers whose behavior no single 0.57 dispatcher reproduces.
local M = {}

-- Hyprlang `fullscreenstate I C`: from exactly (I, C) return to (0, 0); from
-- any other state set (I, C). The Lua "toggle" action instead compares each
-- field separately, so from (2, 2) it would leave fullscreen rather than
-- switch to (2, 0).
function M.fullscreen_state(internal, client)
  return function()
    local window = hl.get_active_window()
    if not window then
      return
    end
    local at_target = window.fullscreen == internal and window.fullscreen_client == client
    return hl.dispatch(hl.dsp.window.fullscreen_state({
      internal = internal,
      client = client,
      action = at_target and "unset" or "set",
    }))
  end
end

-- Replaces `hyprctl keyword cursor:zoom_factor ...`; 0.57 has no keyword IPC.
function M.zoom_in()
  local zoom = hl.get_config("cursor.zoom_factor")
  hl.config({ cursor = { zoom_factor = zoom + 1 } })
end

function M.zoom_reset()
  hl.config({ cursor = { zoom_factor = 1 } })
end

return M
