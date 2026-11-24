# shellcheck shell=bash
# Managed by chezmoi. Sourced by the Hyprland 0.57 helper scripts in ~/.local/bin.
#
# 0.57 speaks Lua over IPC. `hyprctl dispatch EXPR` evaluates
# `return hl.dispatch(EXPR)` and `hyprctl eval CHUNK` runs a chunk. Both reply
# "ok" or error/warning text, and hyprctl exits 0 either way, so every caller
# must check the reply. There is no `hyprctl keyword` any more.

# Print STRING as a Lua string literal. Every byte outside a small safe set
# becomes a decimal escape (\ddd), so the literal never contains a quote,
# backslash sequence, newline, ';' or '/'. The last two matter beyond Lua:
# hyprctl itself routes any request containing "/--batch", "/instances",
# "/hyprsunset" (and others) to a different handler.
hypr_lua_str() {
  local LC_ALL=C
  local s=$1 out='' c i
  for ((i = 0; i < ${#s}; i++)); do
    c=${s:i:1}
    case $c in
      [A-Za-z0-9_.,:+=@%\ -]) out+=$c ;;
      *)
        printf -v c '\\%03d' "'$c"
        out+=$c
        ;;
    esac
  done
  printf '"%s"' "$out"
}

# hypr_workspace_selector VAR JSON
# Sets VAR to the selector of a normal workspace descriptor such as
# `hyprctl activeworkspace -j`: the id when numbered, else name:<address>
# (0.57 named workspaces have no id). Any other shape fails, so callers can
# stop before sending anything. The '.' sentinel keeps trailing newlines.
hypr_workspace_selector() {
  local sel
  sel=$(jq -ej 'if type == "object" and .type == "normal" and (.name | type) == "string"
      and (.address | type) == "string" and .address != ""
      and ((has("id") | not) or ((.id | type) == "number" and .id == (.id | floor) and .id >= 1))
    then (if has("id") then .id | tostring else "name:" + .address end) + "."
    else error("unexpected workspace descriptor: \(tojson)") end' <<<"$2") || return 1
  printf -v "$1" '%s' "${sel%.}"
}

# hypr_ipc dispatch|eval CODE
# Runs one request and succeeds only on an "ok" reply. Anything else (Lua
# errors, dispatcher warnings such as "window not found") goes to stderr.
hypr_ipc() {
  local kind=$1 code=$2 reply
  case $kind in dispatch | eval) ;; *)
    printf 'hypr_ipc: unsupported request %s\n' "$kind" >&2
    return 2
    ;;
  esac
  # hyprctl reads any argument that starts with '-' as one of its own flags
  # and prints usage, e.g. a chunk that opens with a Lua comment.
  [[ $code == -* ]] && code=" $code"
  reply=$(hyprctl "$kind" "$code") || {
    printf 'hyprctl %s failed: %s\n' "$kind" "$code" >&2
    return 1
  }
  [[ $reply == ok ]] && return 0
  printf 'hyprctl %s %s: %s\n' "$kind" "$code" "$reply" >&2
  return 1
}

# Reload the configuration and require an empty configerrors report.
# Run configerrors immediately: in 0.57 any later eval/dispatch from any client
# clears the stored errors.
hypr_reload_checked() {
  local reply errors
  reply=$(hyprctl reload) || {
    printf 'hyprctl reload failed\n' >&2
    return 1
  }
  [[ $reply == ok ]] || {
    printf 'hyprctl reload: %s\n' "$reply" >&2
    return 1
  }
  errors=$(hyprctl configerrors) || {
    printf 'hyprctl configerrors failed\n' >&2
    return 1
  }
  [[ -z ${errors//[[:space:]]/} ]] || {
    printf 'configuration errors after reload:\n%s\n' "$errors" >&2
    return 1
  }
}
