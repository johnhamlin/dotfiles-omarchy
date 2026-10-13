# Shared daemon temporarily disabled: use standalone Codex in tmux.
function codex --wraps codex --description 'Run standalone Codex'
    command codex $argv
end
