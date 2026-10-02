function tmux --description 'Attach or list the personal workflow from a bare shell'
    # Commands inside tmux retain its current server. Options and other
    # commands retain native behavior, including explicit -L/-S sockets.
    if not set -q TMUX
        if test (count $argv) -eq 0
            command tmux-view
            return $status
        end
        if test (count $argv) -eq 1
            switch $argv[1]
                case a attach attach-session
                    command tmux-view --recover
                    return $status
                case ls list-sessions
                    command tmux -L personal $argv
                    return $status
            end
        end
    end
    command tmux $argv
end
