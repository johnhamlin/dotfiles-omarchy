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

local function monitor_at(x, y)
  for _, m in ipairs(hl.get_monitors()) do
    local w, h = m.mode.width, m.mode.height
    if x >= m.x and x < m.x + w and y >= m.y and y < m.y + h then
      return m
    end
  end
  return nil
end

local function window_monitor(w)
  if w.size.x <= 0 or w.size.y <= 0 then
    return nil
  end
  return monitor_at(w.at.x + w.size.x / 2, w.at.y + w.size.y / 2)
end

-- Hyprland 0.57.2 bug (ITarget::swap -> CWindowGroupTarget::onUpdateSpace):
-- swapping a grouped window across monitors moves the group target's space and
-- geometry, but leaves member windows' workspace, monitor, and ghost space on
-- the old monitor so the group renders as an invisible hole. Re-syncing via
-- window.move updates all members while ITarget::assignToSpace short-circuits
-- because the group target is already in the destination space.
function M.swap_window(direction)
  return function()
    local active = hl.get_active_window()
    if not active then
      return
    end
    local active_addr = active.address

    local before_ws = {}
    local before_ws_name = {}
    local before_phys_mon = {}
    for _, w in ipairs(hl.get_windows()) do
      if w.mapped and w.workspace and w.monitor then
        local phys = window_monitor(w)
        if phys then
          before_ws[w.address] = w.workspace
          before_ws_name[w.address] = w.workspace.addressable_name
          before_phys_mon[w.address] = phys.id
        end
      end
    end

    local ok = hl.dispatch(hl.dsp.window.swap({ direction = direction }))

    local ws_from_mon = {}
    local ws_name_from_mon = {}
    local desynced_groups = {}
    for _, w in ipairs(hl.get_windows()) do
      if w.mapped and w.workspace and w.monitor then
        local prev_phys = before_phys_mon[w.address]
        local phys_mon = window_monitor(w)
        if phys_mon and prev_phys and phys_mon.id ~= prev_phys then
          ws_from_mon[prev_phys] = before_ws[w.address]
          ws_name_from_mon[prev_phys] = before_ws_name[w.address]
          if w.group and w.group.current and w.group.current.address == w.address and phys_mon.id ~= w.monitor.id then
            desynced_groups[w.address] = {
              mon = phys_mon,
              floating = w.floating,
              x = w.at.x,
              y = w.at.y,
            }
          end
        end
      end
    end

    if next(desynced_groups) == nil then
      return ok
    end

    local function repair(addr, info, follow)
      local target_ws = ws_from_mon[info.mon.id]
      if not (target_ws and target_ws.addressable_name) then
        target_ws = ws_name_from_mon[info.mon.id]
          or info.mon.active_special_workspace
          or info.mon.active_workspace
      end
      if not target_ws then
        return
      end
      hl.dispatch(hl.dsp.window.move({
        workspace = target_ws,
        follow = follow,
        window = "address:" .. addr,
      }))
      if info.floating then
        hl.dispatch(hl.dsp.window.move({
          x = info.x,
          y = info.y,
          relative = false,
          window = "address:" .. addr,
        }))
      end
    end

    for addr, info in pairs(desynced_groups) do
      if addr ~= active_addr then
        repair(addr, info, false)
      end
    end
    if desynced_groups[active_addr] then
      repair(active_addr, desynced_groups[active_addr], true)
    end

    return ok
  end
end

return M
